// A translucent shell around three folded ribbons of light. All paths share
// one set of scratch coordinates. The renderer never reads back the canvas.
const {sin,cos,PI}=Math,turn=2*PI,slices=60
const rails=new Float32Array((slices+1)*4)
const surfaces={
 listening:['#113bb7','#264eea','#288afe','#06dcca','#d5fff9','#afa4ff','#7642fb'],
 speaking:['#4020b1','#6333ee','#a95efe','#ff8adc','#fff0e3','#98edff','#2964ef'],
 thinking:['#132891','#2846db','#456aff','#75bcff','#e1fcff','#d9afff','#763eff'],
 muted:['#445578','#687994','#91a3bc','#b7c8d8','#f4f8fc','#d2dbe9','#798aa4']
}
function stops(g,colors){
 for(let i=0;i<colors.length;i++)g.addColorStop(i/(colors.length-1),colors[i])
 return g
}
export function paintOrbit(ctx,size,phase,gain,mode,compact=false){
 const c=surfaces[mode]||surfaces.listening
 const work=mode==='thinking'
 const strength=work?.22+.14*cos(3*phase):gain
 const radius=size*.5*(compact?1:.92+.065*strength)
 ctx.clearRect(0,0,size,size)
 ctx.save()
 ctx.translate(size*.5,size*.5)
 ctx.scale(radius,radius)
 const spin=phase*.67
 // Each surface uses the same organic contour for a clean silhouette.
 function rim(t){
   return .91+(.025+.039*strength)*sin(3*t-.75+phase*1.28)
      +.015*cos(2*t-phase)+.013*strength*cos(5*t+phase*2)
 }
 const shell=new Path2D()
 for(let n=0;n<128;n++){
   const a=turn*n/128,r=rim(a)
   shell.lineTo(r*cos(a),r*sin(a))
 }
 shell.closePath()
 ctx.fillStyle=stops(ctx.createRadialGradient(.1,.045,.02,0,0,.98),
    ['#faffff',c[4],c[3],c[2],c[0],c[5]])
 ctx.fill(shell)
 for(let i=0;i<3;i++){
   const a=spin+turn*i/3-.91
   const loft=sin(phase*1.31+i*2.1)
   const start=a-1.79
   for(let j=0;j<=slices;j++){
     const u=j/slices,idx=j*4
     const t=start+u*3.86,f=sin(PI*u)
     const twist=.69*sin(PI*u+phase*.89+1.3*i-.66)
     const r=rim(t),outer=r-.072*(1-f)*(1-f)
     const inner=outer-f*f*(.65+.058*loft+.056*strength+.065*sin(2*t+phase))
     const theta=t+f*(.32+.76*twist)
     rails[idx]=outer*cos(t)
     rails[idx+1]=outer*sin(t)
     rails[idx+2]=inner*cos(theta)
     rails[idx+3]=inner*sin(theta)
   }
   ctx.beginPath()
   for(let j=0;j<rails.length;j+=4)ctx.lineTo(rails[j],rails[j+1])
   for(let j=rails.length-2;j>=0;j-=4)ctx.lineTo(rails[j],rails[j+1])
   ctx.closePath()
   const x=cos(a),y=sin(a)
   const pigment=ctx.createLinearGradient(y*.89,-x*.89,-y*.89,x*.89)
   const ramp=i===0?[c[0],c[1],c[6],c[5],c[4],c[2],c[0]]:
     i===1?[c[0],c[2],c[3],c[4],c[3],c[1],c[0]]:
       [c[0],c[6],c[5],c[2],c[1],c[3],c[0]]
   ctx.fillStyle=stops(pigment,ramp)
   ctx.globalAlpha=.87
   ctx.fill()
   const radial=ctx.createLinearGradient(-x*.22,-y*.22,x*.95,y*.95)
   radial.addColorStop(.04,c[0])
   radial.addColorStop(.27,c[1])
   radial.addColorStop(.43,'#ffffff00')
   radial.addColorStop(.75,'#ffffff05')
   radial.addColorStop(.89,c[0])
   radial.addColorStop(.98,c[5])
   radial.addColorStop(1,'#ffffff')
   ctx.fillStyle=radial
   ctx.globalAlpha=.48
   ctx.fill()
   if(compact)continue
   // Keep the strands solid. A gradient for each fine stroke forces
   // expensive per-path compositing when WebKit falls back to software.
   ctx.strokeStyle='#edffff'
   const lines=size<320?10:17
   for(let j=0;j<=lines;j++){
     const w=.5-.5*cos(j*PI/lines)
     ctx.beginPath()
     for(let k=0;k<rails.length;k+=4){
       ctx.lineTo(rails[k]+w*(rails[k+2]-rails[k]),rails[k+1]+w*(rails[k+3]-rails[k+1]))
     }
     const edge=j===0||j===lines
     ctx.globalAlpha=edge?.64:.13+.08*cos(4*w+2*loft)+.16*(2*w-1)**4
     ctx.lineWidth=edge?.009:.0045
     ctx.stroke()
   }
 }
 // Keep the glass highlight fixed relative to the viewer as the folds turn.
 const light=ctx.createRadialGradient(-.36,-.48,0,-.32,-.44,.68)
 light.addColorStop(0,'#ffffffa8')
 light.addColorStop(.37,'#ffffff39')
 light.addColorStop(1,'#ffffff00')
 ctx.globalAlpha=1
 ctx.fillStyle=light
 ctx.fill(shell)
 ctx.strokeStyle='#ecffffcf'
 ctx.lineWidth=.014
 ctx.stroke(shell)
 ctx.restore()
}
