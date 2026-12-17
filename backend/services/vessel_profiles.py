"""Published at-sea reference points. No speed extrapolation or AIS identity matching."""
from dataclasses import asdict, dataclass
from backend.models.wave_resistance import METHOD_URL, PEAK_RATIO, RHO, WaveHull

LENGTH_ESTIMATE = 'https://dergipark.org.tr/en/download/article-file/2675909#page=6'
JINLING_REGISTER = 'https://www.classnk.or.jp/register/regships/one_dsp.aspx?imo=9798337'


# NILIM Technical Note 309, section 5.4, Table 5-4 (fully loaded Ax in m²).
AREA_SOURCE = 'https://www.nilim.go.jp/lab/bcg/siryou/tnn/tnn0309pdf/ks0309.pdf#page=81'
AREA_COEFFICIENTS = {
    'Container ship': (.136, .609),
    'Oil tanker': (.469, .474),
    'Bulk carrier': (.944, .370),
}
CARBON_SOURCE = 'https://wwwcdn.imo.org/localresources/en/KnowledgeCentre/IndexofIMOResolutions/MEPCDocuments/MEPC.346%2878%29.pdf#page=30'
CARBON = {'HFO': 3.114, 'MDO': 3.206, 'MGO': 3.206}


@dataclass(frozen=True)
class VesselProfile:
    id: str
    name: str
    ship_type: str
    dwt: int
    draft_m: float
    variable_tpd: float
    fixed_tpd: float
    variable_fuel: str
    fixed_fuel: str
    rate_note: str
    scope_note: str
    source_label: str
    source_url: str
    overall_m: float
    beam_m: float
    lpp_m: float
    engine_mcr_kw: float
    entrance_fraction: float
    gyration_ratio: float
    geometry_note: str
    dimensions_url: str
    lightship_t: float | None = None
    block_proxy: float | None = None
    additional_source: str | None = None
    fixed_range_tpd: tuple[float, float] | None = None
    specific_fuel_g_kwh: float = 185.0
    speed_knots: float = 12.0

    def __post_init__(self):
        if not (self.overall_m >= self.lpp_m > 0 and self.engine_mcr_kw > 0
                and self.variable_tpd > 0 and self.fixed_tpd >= 0
                and self.specific_fuel_g_kwh > 0):
            raise ValueError('Invalid vessel dimensions or operating point.')
        if (self.lightship_t is None) == (self.block_proxy is None):
            raise ValueError('Provide lightship mass or a reference block coefficient.')
        if self.variable_tpd*1e6/(24*self.specific_fuel_g_kwh) > self.engine_mcr_kw:
            raise ValueError('Reference power exceeds engine rating.')
        self.wave_hull()  # Validate derived dimensions before accepting this profile.

    def wave_hull(self):
        cb = self.block_proxy
        if self.lightship_t is not None:
            cb = (self.dwt+self.lightship_t)*1000/(RHO*self.lpp_m*self.beam_m*self.draft_m)
        return WaveHull(self.lpp_m, self.beam_m, self.draft_m, cb,
                        self.entrance_fraction*self.lpp_m, self.gyration_ratio)

    @property
    def reference_tpd(self):
        return self.variable_tpd + self.fixed_tpd

    @property
    def frontal_area_m2(self):
        alpha, beta = AREA_COEFFICIENTS[self.ship_type]
        return round(10**alpha * self.dwt**beta, 2)

    def describe(self):
        return {**asdict(self), 'reference_tpd': self.reference_tpd,
                'hydrodynamics': {**asdict(self.wave_hull()), 'method_url': METHOD_URL,
                    'model':'Lang & Mao (2021) adaptation at fixed speed',
                    'peak_to_mean_period':round(PEAK_RATIO,4),
                    'spectrum':'Deep-water JONSWAP, mean period treated as Tm01, cosine-squared spread',
                    'calibrated':False},
                'frontal_area_m2': self.frontal_area_m2, 'area_source': AREA_SOURCE,
                'carbon_source': CARBON_SOURCE, 'variable_co2_factor': CARBON[self.variable_fuel],
                'fixed_co2_factor': CARBON[self.fixed_fuel]}


PROFILES = {
    p.id: p for p in (
        VesselProfile(
            'chattanooga', 'Chattanooga', 'Container ship', 12580, 8.3,
            10., 3., 'HFO', 'HFO',
            '10 t/day main engine plus 3 t/day for one running generator.',
            '1,100 TEU, 8.3 m draft. Assumes one auxiliary engine and HFO. Excludes heating and refrigerated containers.',
            'Norse Management · March 2019',
            'https://www.norseship.com/db/TC%20Chattanooga.pdf#page=2',
            overall_m=143.2, beam_m=22.6, lpp_m=143.2*.97**2, engine_mcr_kw=8730,
            lightship_t=4842, entrance_fraction=112/355, gyration_ratio=.27,
            geometry_note='Estimated length between perpendiculars from overall length. Full-load mass from deadweight plus lightship. Bow shape and pitch inertia use the DTC container reference in Table 2.',
            dimensions_url='https://www.norseship.com/db/TC%20Chattanooga.pdf#page=1',
            additional_source=LENGTH_ESTIMATE),
        VesselProfile(
            'damia', 'Damia Desgagnés', 'Oil tanker', 14419, 7.9,
            11.4, 1.75, 'MDO', 'MDO',
            '11.4 t/day main engine plus 1.75 t/day, the midpoint of 1.5–2.0 for auxiliaries.',
            'MDO eco speed, shaft generator off. Assumes no boiler or cargo heating. The sheet quotes light winds and no swell.',
            'Desgagnés · July 2022',
            'https://desgagnes.com/wp-content/uploads/2022/08/damia-technical-data-sheet-2022-07-25.pdf#page=1',
            overall_m=135., beam_m=23.5, lpp_m=129.24, engine_mcr_kw=5450,
            block_proxy=.8005, entrance_fraction=40/174.8, gyration_ratio=.25,
            geometry_note='Published length between perpendiculars. Hull fullness, bow shape and pitch inertia use the chemical tanker reference in Table 3.',
            dimensions_url='https://desgagnes.com/wp-content/uploads/2022/08/damia-technical-data-sheet-2022-07-25.pdf#page=1',
            fixed_range_tpd=(1.5, 2.0),
            # Main engine at 48% of 5,450 kW on the published eco setting.
            specific_fuel_g_kwh=round(11.4e6 / (24 * 5450 * .48), 2)),
        VesselProfile(
            'jinling-confidence', 'Jinling Confidence', 'Bulk carrier', 40320, 10.75,
            17.5, .1, 'HFO', 'MGO',
            '17.5 t/day of intermediate fuel oil plus 0.1 t/day of low-sulphur marine gas oil.',
            'Good-weather eco rate without guarantee. Treats IFO as HFO and MGO as a fixed daily use. The sheet gives no engine split.',
            'Orient Shipping · July 2022',
            'https://www.orient.nl/wp-content/uploads/2022/07/Jinling-Confidencecuft-07072022.pdf#page=1',
            overall_m=179.95, beam_m=32., lpp_m=177., engine_mcr_kw=6100,
            lightship_t=9944.7, entrance_fraction=51/285, gyration_ratio=.25,
            geometry_note='ClassNK moulded length approximates length between perpendiculars. Full-load mass from deadweight plus lightship. Bow shape and pitch inertia use the bulk carrier reference in Table 2.',
            dimensions_url='https://www.orient.nl/wp-content/uploads/2022/07/Jinling-Confidencecuft-07072022.pdf#page=1',
            additional_source=JINLING_REGISTER),
    )
}


def get_profile(profile_id, speed_knots):
    if profile_id is None:
        return None
    profile = PROFILES.get(profile_id)
    if profile is None:
        raise ValueError('Unknown vessel profile. Choose a listed vessel or enter a custom burn rate.')
    if speed_knots != profile.speed_knots:
        raise ValueError('This vessel profile is for 12 knots. Use custom fuel input for another speed.')
    return profile
