"""Fixed-speed adaptation of Lang & Mao (2021), sections 2.1–2.4.

Calculate the extra resistance at the requested speed, not a voluntary speed
change. Deep water, one directional JONSWAP sea, no credit for net wave thrust.
The response is linear in spectral energy. Precompute an Hs=1 m lookup per
ship and speed so the route search and final voyage use the same integral.
"""
from dataclasses import dataclass
from functools import lru_cache
import math

import numpy as np


METHOD_URL = 'https://doi.org/10.1007/s11804-021-00224-z'
GRAVITY = 9.80665
RHO = 1025.0
MIN_PERIOD, MAX_PERIOD = 1., 30.
PERIOD_STEP, ANGLE_STEP = .1, 2.


@dataclass(frozen=True)
class WaveHull:
    lpp_m: float
    beam_m: float
    draft_m: float
    block_coefficient: float
    entrance_m: float
    gyration_ratio: float

    def __post_init__(self):
        dims = (self.lpp_m, self.beam_m, self.draft_m, self.entrance_m)
        if not all(math.isfinite(v) and v > 0 for v in dims) or not (
                self.lpp_m > self.beam_m > self.draft_m and self.entrance_m < self.lpp_m
                and 0 < self.block_coefficient < 1 and 0 < self.gyration_ratio < .5):
            raise ValueError('Invalid hull geometry or mass distribution.')


def usable_waves(height, period, direction):
    # A reported zero height needs no period or direction. Missing height
    # must never receive this exception.
    return height == 0 or (height is not None and math.isfinite(height) and height > 0
                           and period is not None and MIN_PERIOD <= period <= MAX_PERIOD
                           and direction is not None and math.isfinite(direction))


def _regular(hull, speed_ms, omega, beta):
    """Force per squared wave amplitude, N/m². beta in radians, zero at bow."""
    length, beam = hull.lpp_m, hull.beam_m
    cb, ky = hull.block_coefficient, hull.gyration_ratio
    fr = speed_ms / math.sqrt(GRAVITY * length)
    cos_b = np.cos(beta)
    k = omega**2 / GRAVITY
    wavelength = 2 * np.pi / k
    # Reflection, equations 2–5 and 13. Midpoint quadrature never samples
    # the isolated floor/ceiling transitions at 0, 90 or 180 degrees.
    bluntness = 2.25 * math.sin(math.atan(beam / (2*hull.entrance_m)))**2
    advance = 1 + max(68 - 310*bluntness, 10)*fr
    ke = k * (1 + omega*speed_ms/GRAVITY * cos_b)**2
    immersion = -np.expm1(-2 * ke * hull.draft_m)
    exponent = np.where(cos_b >= 0, np.floor(cos_b)-np.ceil(cos_b),
                        -1.5*(np.floor(cos_b)+np.ceil(cos_b)))
    reflection = (.5 * RHO * GRAVITY * beam * bluntness * advance * immersion
                  * (.19 / cb) * (wavelength/length)**(fr - 1.11)
                  * fr**(exponent*fr) * cos_b)

    # Heave and pitch response, equations 6–11, 14–15 and table 1.
    upper, lower = math.ceil(ky/.25), math.floor(ky/.25)
    a1 = 60.3 * cb**(.34-fr)
    a2 = (.0072 + .24*fr if fr < .12 else
          fr**(2.3-1.05*cb) * math.exp((-2-upper-lower)*fr))
    scale = (math.sqrt(length/GRAVITY) * ky**(1/(.4567*cb/ky + 1.689))
             * max(.05, fr)**.143 / (1.09+.08*upper))
    correction = np.interp(np.degrees(beta), [0,30,45,60,90,120,135,150,180],
                           [1,.925,.9,.8,.75,.7,.7,.7,.6])
    w = omega * scale * correction
    fine = cb < .75
    b = np.where(w < 1, 19.77*cb/ky - 36.39 if fine else 11, -12.5 if fine else -5.5)/upper
    slope = 566*(length/beam)**-2.66
    d = np.where(w < 1, 14 if fine else 2*slope, -6*slope)
    response = 4*a1*a2 * np.exp(b*np.log(w) + (b/d)*(1-w**d))
    response *= np.exp(-(beta/np.pi)**(4*math.sqrt(fr)))
    roll = (wavelength/beam*np.maximum(cos_b, .45))**(-6*fr) * np.sin(beta)
    return reflection + RHO * GRAVITY * beam**2/length * (response+roll)


def _shape(x):
    """Unnormalised JONSWAP density at x = angular frequency / peak frequency."""
    sigma = np.where(x <= 1, .07, .09)
    return x**-5 * np.exp(-1.25*x**-4) * 3.3**np.exp(-.5*((x-1)/sigma)**2)


def _peak_ratio():
    # Derive Tp/Tm01 from the moments of this spectrum. Forecast wave_period
    # is interpreted as Tm01. It is not a measured peak period.
    x = np.geomspace(.4, 100, 4096)
    mass = _shape(x) * np.gradient(x)
    return float((x*mass).sum()/mass.sum())


PEAK_RATIO = _peak_ratio()


def _integrate(hull, speed_ms, periods, angles, n_freq=768, n_dir=180):
    """Equations 16–18. Return a table indexed by mean period and heading."""
    omega = np.geomspace(.055, 160, n_freq)
    peak = 2*np.pi / (np.asarray(periods)[:,None]*PEAK_RATIO)
    mass = _shape(omega / peak) * np.gradient(omega)
    # Variance m0=Hs²/16. A sinusoid of amplitude a has variance a²/2.
    mass /= 8 * mass.sum(axis=1, keepdims=True)
    beta = (np.arange(n_dir)+.5)*np.pi/n_dir
    heading = np.radians(angles)[:,None]
    # Fold the port and starboard halves of the cosine-squared spread.
    weights = sum(np.maximum(np.cos(heading + sign*beta), 0)**2 for sign in (-1,1))
    weights /= weights.sum(axis=1, keepdims=True)
    regular = _regular(hull, speed_ms, omega[:,None], beta)
    return np.maximum((mass @ regular) @ weights.T, 0)


@lru_cache(maxsize=12)
def _table(hull, speed_ms):
    periods = np.linspace(MIN_PERIOD, MAX_PERIOD, 1+round((MAX_PERIOD-MIN_PERIOD)/PERIOD_STEP))
    angles = np.linspace(0, 180, 1+round(180/ANGLE_STEP))
    return _integrate(hull, speed_ms, periods, angles).tolist()


def added_resistance_n(hull, speed_ms, height, period, relative_angle_deg):
    """Bilinear interpolation of the spectrum integral on both axes."""
    if not usable_waves(height, period, relative_angle_deg):
        return None
    if height == 0:
        return 0.
    table = _table(hull, speed_ms)
    x = (period-MIN_PERIOD)/PERIOD_STEP
    y = abs((relative_angle_deg+180) % 360 - 180)/ANGLE_STEP
    i, j = min(int(x), len(table)-2), min(int(y), len(table[0])-2)
    u, v = x-i, y-j
    left, right = table[i], table[i+1]
    return height**2 * ((1-u)*((1-v)*left[j]+v*left[j+1]) +
                        u*((1-v)*right[j]+v*right[j+1]))
