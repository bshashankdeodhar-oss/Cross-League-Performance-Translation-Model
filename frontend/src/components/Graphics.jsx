import { useId } from 'react';

export function Brand() {
  return <div className="brand"><img src="/favicon.svg" width="38" height="38" alt="" />TransferWorth</div>;
}

// A decorative tactics board, separate from the player's measured data.
export function Pitch() {
  return <svg aria-hidden="true" className="pitch" viewBox="0 0 720 460" fill="none">
    <defs>
      <linearGradient id="grass" x1="0" y1="1" x2="1" y2="0">
        <stop stopColor="#06493c"/><stop offset="1" stopColor="#269364"/>
      </linearGradient>
      <pattern id="cut" width="110" height="460" patternUnits="userSpaceOnUse">
        <rect width="55" height="460" fill="#05382e" opacity=".15"/>
      </pattern>
      <pattern id="mesh" width="15" height="15" patternUnits="userSpaceOnUse">
        <circle cx="4" cy="4" r="1.1" fill="#cbffda" opacity=".25"/>
      </pattern>
      <radialGradient id="halo"><stop stopColor="#c5ff6e" stopOpacity=".5"/><stop offset="1" stopColor="#c5ff6e" stopOpacity="0"/></radialGradient>
    </defs>
    <rect width="720" height="460" fill="url(#grass)"/>
    <rect width="720" height="460" fill="url(#cut)"/>
    <rect width="720" height="460" fill="url(#mesh)"/>
    <g stroke="#d1ffdc" strokeOpacity=".45" strokeWidth="2.1">
      <path d="M30 24H690V436H30zM360 24V436M30 105H134V355H30M690 105H586V355H690M30 171H65V289H30M690 171H655V289H690M690 205H705V255H690M30 205H15V255H30"/>
      <circle cx="360" cy="230" r="58"/>
      <path d="M134 184a58 58 0 0 1 0 92M586 184a58 58 0 0 0 0 92M676 24a14 14 0 0 0 14 14M676 436a14 14 0 0 1 14-14"/>
    </g>
    {[100,360,620].map(x => <circle key={x} cx={x} cy="230" r="3.5" fill="#ebfff5" opacity=".7"/>)}
    <g stroke="#b3dfcd" strokeWidth="4" strokeLinecap="round" opacity=".65">
      {[ [245,158],[397,140],[431,245],[530,125],[530,284],[321,327],[620,175] ].map(([x,y]) =>
        <path key={x+'-'+y} transform={'translate('+x+' '+y+')'} d="M-6 -6L6 6M-6 6L6 -6"/>)}
    </g>
    <path d="M155 212Q195 342 284 276T448 195" stroke="white" strokeWidth="2.5" strokeDasharray="8 8" opacity=".8"/>
    <path d="M448 195Q496 365 603 264" stroke="#ccff76" strokeWidth="3.5" strokeDasharray="8 7"/>
    <path d="M586 264L605 262L600 281" stroke="#ccff76" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round"/>
    <circle cx="448" cy="195" r="78" fill="url(#halo)"/>
    <circle cx="448" cy="195" r="32" stroke="#ccff76" strokeOpacity=".55" strokeWidth="2"/>
    <circle cx="448" cy="195" r="21" fill="#ccff76" stroke="#164636" strokeWidth="3"/>
    <circle cx="448" cy="195" r="7" fill="#164636"/>
    {[[155,212],[284,276],[358,110],[196,340],[512,343],[473,70]].map(([x,y]) =>
      <g key={x}><circle cx={x} cy={y} r="14" fill="#123f35" stroke="#f1fff9" strokeWidth="3"/>
        <circle cx={x} cy={y} r="6" fill="white"/></g>)}
  </svg>;
}

const kits = {
  'Bayern Munich': ['#e92040','#c31631','#fff'],
  'Real Madrid': ['#fff','#f4f3fc','#4e4c82'],
  'Barcelona': ['#15499b','#b1214c','#ffcb51'],
  'Atalanta': ['#1a60c0','#102641','#eee'],
  'Manchester City': ['#7ec8f5','#71b9ec','#fff'],
  'Liverpool': ['#de1833','#c91b2d','#fff'],
  'Arsenal': ['#e32235','#d61c31','#fff'],
  'Leverkusen': ['#1f2632','#2a3541','#ff4356'],
};

export function Shirt({ team }) {
  const id = useId();
  const [main, stripe, trim] = kits[team] ?? ['#007561','#067d6d','#c8ff85'];
  return <svg className="shirt" aria-hidden="true" viewBox="0 0 64 64">
    <defs>
      <path id={id} d="M23 6L12 10 2 26 14 33 17 28 16 57Q32 60 48 57L47 28 50 33 62 26 52 10 41 6Q32 15 23 6Z"/>
      <clipPath id={id+'cut'}><use href={'#'+id}/></clipPath>
    </defs>
    <use href={'#'+id} fill={main} stroke="#13312d" strokeOpacity=".13" strokeWidth="1.5" strokeLinejoin="round"/>
    <g clipPath={'url(#'+id+'cut)'}>
      <path stroke={stripe} strokeWidth="8" d="M16 8V60M32 8V60M48 8V60"/>
      <path d="M14 10L17 29 13 34 0 27ZM50 10L47 29 51 34 64 27Z" fill={team==='Arsenal' ? '#fff' : main}/>
      <path d="M1 23L16 31M48 31L63 23M21 5Q32 24 43 5" stroke={trim} strokeWidth="3" fill="none"/>
      <path d="M17 30L23 49 19 46 18 59H12ZM47 30L41 49 45 46 46 59H52Z" opacity=".1"/>
      <path d="M37 21H43V26L40 28 37 26Z" fill={trim}/>
    </g>
  </svg>;
}
