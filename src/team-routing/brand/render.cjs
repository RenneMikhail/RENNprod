// Draws the pictures and films of the bot from the eye mark, the camera and the colours of the site: node render.cjs, or only some of them: node render.cjs wallpaper
// Needs playwright, ffmpeg and the JetBrains Mono font. Films are drawn frame by frame, so every run gives the same result.
const {chromium}=require('playwright');const fs=require('fs');const {spawn}=require('child_process');
const FPS=30;
const hero='data:image/jpeg;base64,'+fs.readFileSync(__dirname+'/../../../docs/shooting/media/hero-bg.jpg','base64');
const base=(w,h,css)=>`<meta charset=utf8><style>*{box-sizing:border-box;margin:0}body{overflow:hidden;position:relative;width:${w}px;height:${h}px;color:#f4f1e9;font-family:"JetBrains Mono",monospace;background:#0b0c0d}img,i{position:absolute;display:block}${css}</style>`;
const eye=(w,s=3)=>`<svg class="eye" viewBox="0 0 100 60" width="${w}" style="display:block;overflow:visible"><g class="lid"><path d="M4 30Q50 -16 96 30Q50 76 4 30Z" fill="none" stroke="#ffad29" stroke-width="${s}"/><circle class="iris" cx="50" cy="30" r="13" fill="#ffad29"/></g></svg>`;
const name=(k,css='')=>`<div class="name" style="position:absolute;display:flex;align-items:center;gap:${18*k}px;font-size:${44*k}px;font-weight:800;white-space:pre;${css}">${eye(84*k)}<span>${[...'RENN '].map(c=>`<b>${c}</b>`).join('')}${[...'Prod'].map(c=>`<b class="p">${c}</b>`).join('')}</span></div>`;
const nameCss='.name b{display:inline-block;font-weight:800}.name .p{font-weight:500;color:#ffad29}';

// The camera stands in the middle, a little out of focus and darker to the edges, as with the iris closed down, so the messages stay readable.
// Above and below its own smoke and light go on, stretched and blurred.
const wall=(w,h)=>{const tall=h>w,cw=tall?w*1.22:h*1.12,ch=cw*.968,top=tall?h*.5-ch*.52:h*.5-ch/2,left=tall?-w*.13:w-cw;
 return base(w,h,nameCss+`.far{left:-12%;top:-8%;width:124%;height:116%;object-fit:fill;filter:blur(${Math.min(w,h)*.075}px) brightness(.5) saturate(1.05)${tall?'':';transform:scaleX(-1)'}}
 .cam{left:${left}px;top:${top}px;width:${cw}px;filter:blur(${Math.min(w,h)*.0045}px) brightness(.76);-webkit-mask-image:${tall?'linear-gradient(transparent 1%,#000 24%,#000 76%,transparent 99%)':'linear-gradient(90deg,transparent 2%,#000 34%)'}}
 .dim{inset:0;background:radial-gradient(ellipse 72% 52% at ${tall?'46% 47%':'66% 50%'},transparent 35%,#0b0c0d99),linear-gradient(#0b0c0dcc,#0b0c0d22 30%,#0b0c0d22 68%,#0b0c0dcc)}`)+`<img class="far" src="${hero}"><img class="cam" src="${hero}"><i class="dim"></i>${name(tall?1.75:1.2,tall?'left:50%;top:15.5%;transform:translateX(-50%)':'left:5%;top:9%')}`};

const pictures={
 'wallpaper-phone':[1290,2796,wall(1290,2796)],'wallpaper-desktop':[2560,1440,wall(2560,1440)],
 avatar:[800,800,base(800,800,'body{display:grid;place-items:center;background:radial-gradient(circle at 78% 12%,#54401b,transparent 62%),#101214}')+eye(560,4.2)],
 welcome:[1280,720,base(1280,720,nameCss+'.cam{right:-40px;top:-60px;width:860px;-webkit-mask-image:linear-gradient(90deg,transparent 2%,#000 38%)}.dim{inset:0;background:linear-gradient(90deg,#0b0c0d 28%,transparent 62%)}.glow{right:222px;top:86px;width:470px;height:470px;border-radius:50%;background:radial-gradient(circle,#ffb43a,#ff8c0066 30%,transparent 68%);mix-blend-mode:screen}')+`<img class="cam" src="${hero}"><i class="glow"></i><i class="dim"></i>${name(1.25,'left:60px;top:56px')}<div style="position:absolute;left:64px;bottom:64px;font-weight:800;font-size:68px;line-height:1.12;letter-spacing:-2px">Ваша идея.<br>Наш кадр.</div>`]};
const films={avatar:4,welcome:6};  // seconds; the first frame is the picture itself and the last one meets it

// t runs from 0 to 1 over the film
const pose=([t,seconds])=>{const all=s=>document.querySelectorAll(s),near=(at,wide)=>{const d=Math.abs(t*seconds-at)/wide;return d<1?(1+Math.cos(d*Math.PI))/2:0};
 const blink=Math.max(near(seconds*.55,.16),near(seconds*.55+.36,.14)),look=near(seconds*.25,.6)-near(seconds*.8,.6);
 for(const e of all('.lid')){e.style.transformOrigin='50px 30px';e.style.transform=`scaleY(${1-.94*blink})`}
 for(const e of all('.iris'))e.style.transform=`translateX(${look*11}px)`;
 all('.name b').forEach((b,i)=>{const k=near(seconds*.3+i*.09,.32);b.style.transform=`translateY(${-9*k}px)`;b.style.textShadow=`0 0 ${26*k}px #ffad29`});
 const wave=(1-Math.cos(t*2*Math.PI))/2;for(const e of all('.glow'))e.style.opacity=.55*wave;for(const e of all('.cam'))if(document.querySelector('.glow'))e.style.transform=`scale(${1+.035*wave})`};

(async()=>{const browser=await chromium.launch();
 for(const [file,[width,height,html]] of Object.entries(pictures).filter(([f])=>f.startsWith(process.argv[2]||''))){
  const page=await browser.newPage({viewport:{width,height}});await page.setContent(html);await page.evaluate(()=>Promise.all([document.fonts.ready,...[...document.images].map(i=>i.decode())]));
  if(films[file])await page.evaluate(pose,[0,films[file]]);
  await page.screenshot({path:`${__dirname}/${file}.jpg`,type:'jpeg',quality:92});
  if(films[file]){const n=films[file]*FPS,out=spawn('ffmpeg',['-y','-loglevel','error','-f','image2pipe','-c:v','mjpeg','-r',FPS,'-i','-','-an','-c:v','libx264','-crf','20','-preset','slow','-pix_fmt','yuv420p','-movflags','+faststart',`${__dirname}/${file}.mp4`],{stdio:['pipe','inherit','inherit']});
   for(let i=0;i<n;i++){await page.evaluate(pose,[i/n,films[file]]);out.stdin.write(await page.screenshot({type:'jpeg',quality:95}))}
   out.stdin.end();await new Promise(done=>out.on('close',done))}
  await page.close()}
 await browser.close()})();
