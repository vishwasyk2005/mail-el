export const themeKey='route-optimizer.theme';

// Run before first paint, including on a direct link to a dashboard tab.
export const themeInit=`try{if(localStorage.getItem('${themeKey}')==='light')document.documentElement.dataset.theme='light'}catch{}`;

export function isLightMode(){
 return typeof document!=='undefined' && document.documentElement.dataset.theme==='light';
}

export function saveTheme(light:boolean){
 const theme=light?'light':'dark';
 document.documentElement.dataset.theme=theme;
 try{localStorage.setItem(themeKey,theme)}catch{/* The current tab can still change themes. */}
}
