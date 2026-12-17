import type { Metadata } from 'next';
import localFont from 'next/font/local';
import './globals.css';
import './refinements.css';
import './fleet.css';
import './fleet-planner.css';
import './ocean-theme.css';
import './fuel-prices.css';
import './appearance.css';
import {themeInit} from '../lib/theme';
const uiFont=localFont({
 src:'../node_modules/next/dist/next-devtools/server/font/geist-latin.woff2',
 weight:'100 900',display:'swap',variable:'--ui-font'
});
export const metadata: Metadata = {title:'Route Optimizer · Ocean Operations',description:'Green shipping routes and vessel intelligence for ocean operations.',icons:{icon:'/favicon.svg'}};
export default function RootLayout({children}:{children:React.ReactNode}){
 return <html lang="en" className={uiFont.variable} suppressHydrationWarning>
  <head><script dangerouslySetInnerHTML={{__html:themeInit}}/></head>
  <body>{children}</body>
 </html>
}
