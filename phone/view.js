import {createElement,Menu,SquarePen,ChevronDown,ChevronRight,ArrowUp,Plus,X,Check,Square,Mic,SlidersHorizontal,Image,Paperclip,Box,Globe,Search,MessageSquare,Copy,LayoutGrid,ArrowUpRight,Layers,Brain,LogOut,RotateCcw,CodeXml,FileText,AudioLines,ArrowDown,Zap,Telescope,Clock,PanelLeft,Settings2,Sparkles,Sun,Moon,Monitor,Scan,Lightbulb,ArrowRight,Ellipsis,BookOpen} from 'lucide'
const icons={menu:Menu,pen:SquarePen,down:ChevronDown,right:ChevronRight,up:ArrowUp,add:Plus,close:X,tick:Check,stop:Square,mic:Mic,mode:SlidersHorizontal,photo:Image,file:Paperclip,cube:Box,world:Globe,search:Search,chat:MessageSquare,copy:Copy,tools:LayoutGrid,jump:ArrowUpRight,layers:Layers,memory:Brain,exit:LogOut,again:RotateCcw,code:CodeXml,quote:FileText,sound:AudioLines,bottom:ArrowDown,bolt:Zap,deep:Telescope,clock:Clock,panel:PanelLeft,settings:Settings2,spark:Sparkles,sun:Sun,moon:Moon,monitor:Monitor,scan:Scan,idea:Lightbulb,next:ArrowRight,more:Ellipsis,book:BookOpen}
export const $=s=>document.querySelector(s)
export function node(tag,cls='',text){
 const e=document.createElement(tag); if(cls)e.className=cls;if(text!=null)e.textContent=text;return e
}
export function icon(name,size=22){
 return createElement(icons[name],{width:size,height:size,fill:name==='stop'?'currentColor':'none','stroke-width':name==='up'?2.25:1.75,'aria-hidden':true})
}
export function btn(label,glyph,action,cls='icon'){
 const e=node('button',cls);e.type='button';e.setAttribute('aria-label',label);e.title=label
 if(glyph)e.append(icon(glyph)); if(action)e.addEventListener('click',action);return e
}
export function row(text,name,cb,hint,end){
 const b=btn(text,name,cb,'item'); const box=node('span','itemText',text)
 if(hint)box.append(node('small','',hint));b.append(box)
 if(end)b.append(icon(end,18));return b
}
export function wave(){
 // Static interference contours. A single SVG, no animation loop or remote fonts.
 const paths=[]
 for(let i=0;i<32;i++){
  const t=i/31,d=[]
  // Match heights and slopes at 21-unit intervals. Each curve uses 20
  // cubics, avoiding thousands of short line segments on the first frame.
  for(let x=0;x<=420;x+=21){
    const a=x*.019-1.42+t*2.7,b=x*.033-1.8-1.4*t
    const y=58+Math.sin(a)*(31+10*t)+Math.cos(b)*10+20*t
    const dy=7*(Math.cos(a)*.019*(31+10*t)-Math.sin(b)*.33)
    if(x)d.push((x-7)+' '+(y-dy).toFixed(2)+' ')
    d.push((x?'':'M')+x+' '+y.toFixed(2))
    if(x<420)d.push('C'+(x+7)+' '+(y+dy).toFixed(2)+' ')
  }
  paths.push('<path d="'+d.join('')+'" opacity="'+(.25+.55*Math.sin(t*Math.PI)).toFixed(2)+'"/>')
 }
 const e=node('div','signal')
 e.innerHTML='<svg aria-hidden="true" viewBox="0 0 420 140" preserveAspectRatio="none" fill="none" stroke="currentColor" stroke-width=".92">'+paths.join('')+'</svg>'
 return e
}
