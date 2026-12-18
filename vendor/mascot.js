// 首屏片场里的妙妙鹅：站在片墙前的地上，打开影片时自己跑到播放器旁边（镜头不动），转身抬头看着影片中心，关掉再走回来。
// 鼠标来逗它时先理鼠标（看鼠标、抱头、抱肚子、拍），鼠标走了再回去看片。
// 企鹅本身（模型、骨骼动作、扭头、表情、鼠标逗它）和流水线那一屏是同一份：/workflow/miaomiao.js。模型只加载一次，两边共用。
// 这里只管片场的事：彩色材质（炭黑羽毛、暖白肚皮、金黄嘴和脚、日落色护目镜）、灯光和地上的影子、
// 镜头跟着片场的 CSS 3D 相机走（render(pose)）、走到哪（point）、看片时左右张望（watch）、鼠标的位置（整页的 pointermove）。
// 场景坐标：片场里的一点 (x, y, z) 在这里是 (x, −y, −z)；企鹅 86 个单位高。
import {
  Box3, CanvasTexture, Color, DirectionalLight, Group, HemisphereLight, Mesh,
  MeshBasicMaterial, PerspectiveCamera, PlaneGeometry, Raycaster, Scene, ShaderMaterial, SpotLight, SRGBColorSpace,
  Vector2, Vector3, WebGLRenderer
} from 'three';
import { aimAt, angD, face, loadMiaomiao, makeMiaomiao, MARK_GLSL, stepMiaomiao, toAct } from '../workflow/miaomiao.js';

function softShadow(width, depth, opacity, x, z) {
  const image = document.createElement('canvas');
  image.width = image.height = 128;
  const context = image.getContext('2d');
  const gradient = context.createRadialGradient(64,64,3,64,64,62);
  gradient.addColorStop(0,'#000');
  gradient.addColorStop(.43,'#0009');
  gradient.addColorStop(1,'#0000');
  context.fillStyle = gradient;
  context.fillRect(0,0,128,128);
  const shadow = new Mesh(new PlaneGeometry(width,depth),new MeshBasicMaterial({
    map:new CanvasTexture(image), opacity, transparent:true, depthWrite:false
  }));
  shadow.rotation.x = -Math.PI/2;
  shadow.position.set(x,1,z);
  shadow.renderOrder = -1;
  return shadow;
}

function lightPool() {
  const pool = new Mesh(new PlaneGeometry(550,490),new ShaderMaterial({
    transparent:true, depthWrite:false,
    vertexShader:`
      varying vec2 floorUV;
      void main() {
        floorUV = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }`,
    fragmentShader:`
      varying vec2 floorUV;
      void main() {
        float radius = length((floorUV - vec2(0.49, 0.51)) * 2.0);
        float softness = exp(-4.8 * radius * radius) * (1.0 - smoothstep(0.62, 1.0, radius));
        gl_FragColor = vec4(0.94, 0.92, 0.88, softness * 0.14);
      }`
  }));
  pool.rotation.x = -Math.PI/2;
  pool.position.set(15,.2,16);
  pool.renderOrder = -2;
  return pool;
}

// 护目镜：日落色的亮面漆，横着从品红经红到橙（颜色取自原来首屏那版模型的护目镜贴图），眼睛是表情图集里的那一格，自己发光。
// 沿用模型自带的护目镜材质（清漆、粗糙度），只把底色换成渐变、自发光换成眼睛；表情格子由 miaomiao.js 每帧写进 cell
const VISOR_A = new Color('#ff1792'), VISOR_B = new Color('#ff3651'), VISOR_C = new Color('#ff891b'), VISOR_INK = new Color('#fff6ea');
function visorMaterial(source, atlas, cell) {
  const material = source.clone();
  material.color.set(0xffffff);
  material.emissive.set(0x000000);
  material.onBeforeCompile = shader => {
    Object.assign(shader.uniforms, {
      uAtlas:{value:atlas}, uCell:{value:cell}, uMark:{value:1},
      uA:{value:VISOR_A}, uB:{value:VISOR_B}, uC:{value:VISOR_C}, uInk:{value:VISOR_INK}
    });
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>','#include <common>\nvarying vec2 vFace;')
      .replace('#include <uv_vertex>','#include <uv_vertex>\nvFace = uv;');
    shader.fragmentShader = shader.fragmentShader
      .replace('#include <common>',`#include <common>\nvarying vec2 vFace;\nuniform vec3 uA, uB, uC, uInk;\n${MARK_GLSL}`)
      .replace('#include <color_fragment>',`#include <color_fragment>
        float mark = markAt(vFace);
        float across = pow(clamp((vFace.x - 0.08) / 0.86 + 0.08 * (vFace.y - 0.5), 0.0, 1.0), 1.2);
        vec3 lacquer = across < 0.5 ? mix(uA, uB, across * 2.0) : mix(uB, uC, across * 2.0 - 1.0);
        diffuseColor.rgb *= lacquer * (1.0 - mark);`)
      .replace('#include <emissivemap_fragment>','#include <emissivemap_fragment>\ntotalEmissiveRadiance += uInk * markAt(vFace);');
  };
  material.customProgramCacheKey = () => 'miaomiao-visor';
  return material;
}
// 其余材质用模型自带的颜色；黑绒和肚皮去掉 sheen（掠射光下那层白绒光会把炭黑冲灰），和原来首屏的样子一致
function coloredMaterial(source, atlas, cell) {
  if (source.name.startsWith('Visor')) return visorMaterial(source, atlas, cell);
  const material = source.clone();
  if (/^(Plumage|Bib)/.test(source.name)) material.sheen = 0;
  return material;
}

const HEIGHT = 86;
// 原地时的朝向：从墙那边稍微转向片场
const HOME = -.48;
// 走路的速度：模型里“向前位移”那段动作的速度（每秒 0.27 个模型高度），配“普通走”的步子（一个周期两步，1.04 秒）脚下不打滑。
// 按要求整体提速 50%：速度放到每秒 0.405 个模型高度，步子的播放速度也放到 1.5 倍，脚下同样不打滑。
// 跑：用“快走”那段动作（步子和普通走差不多大，一个周期 0.71 秒，原速每秒走 0.4 个模型高度），放快到 2 倍，像小企鹅倒腾小短腿；
// 速度跟着放到每秒 0.8 个模型高度（约 69 单位/秒），脚下也不打滑
const WALK_RATE = 1.5;
const PACE = .27 * WALK_RATE, RUN = .8, RUN_RATE = 2;
// 看片：身子转向展开的影片、抬头看着它的中心（每帧按影片在画面上的位置算，见 aimAt）；只轻轻晃一晃，不东张西望。
// 晃到哪（相对于对着影片的朝向，弧度）、晃过去用多久、停多久。鼠标来逗它时先理鼠标，鼠标走了再回来看片
const SWAY = [[.07,.9,1.6],[-.05,1.1,2],[.03,.8,1.4],[-.06,1,1.8]];
// 看片时最多抬多少头（影片中心一般比它的头高出不少，抬满会仰得太后）
const WATCH_UP = .7;

export async function mountMascot(canvas,anchor) {
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const renderer = new WebGLRenderer({canvas,alpha:true,antialias:true});
  renderer.setClearColor(0,0);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio,1.5));
  renderer.outputColorSpace = SRGBColorSpace;
  const scene = new Scene();
  const camera = new PerspectiveCamera(50,1,10,6500);
  const stage = new Group();
  stage.position.set(anchor.x,-anchor.y,-anchor.z);
  scene.add(stage,new HemisphereLight(0xfffaf4,0x767b88,.89));

  const key = new SpotLight(0xfff7ed,1_150_000,1550,.36,.95,2);
  key.position.set(-125,690,160);
  key.target.position.set(0,55,0);
  stage.add(key,key.target);
  const rim = new DirectionalLight(0xe8edff,.48);
  rim.position.set(-800,400,-1300);
  const fill = new DirectionalLight(0xfffdfb,.44);
  fill.position.set(-280,245,470);
  scene.add(rim,fill);

  const {gltf,atlas} = await loadMiaomiao();
  const box = new Box3().setFromObject(gltf.scene);
  const scale = HEIGHT/(box.max.y-box.min.y);
  const p = makeMiaomiao(gltf,scale);
  // 材质换成彩色的（每种只换一次，身子和两只翅膀共用）；几何体是和流水线共用的那份，不能在这里释放
  const own = new Map(), meshes = [];
  p.model.traverse(object => {
    if (!object.isMesh) return;
    object.frustumCulled = false;
    if (!own.has(object.material)) own.set(object.material, coloredMaterial(object.material, atlas, p.cell));
    object.material = own.get(object.material);
    meshes.push(object);
  });
  p.yaw0 = p.yawNow = p.myaw = HOME;
  p.g.rotation.y = HOME;
  // walker 管位置和地上的影子（影子不跟着转身），p.g 管朝向
  const castShadow = softShadow(78,89,.62,12,-16);
  const contactShadow = softShadow(53,33,.82,0,0);
  const pool = lightPool();
  const walker = new Group();
  walker.add(castShadow,contactShadow,p.g);
  stage.add(pool,walker);
  canvas.hidden = false;

  // ── 镜头：和片场的 CSS 3D 相机对齐（片场每次换镜头都会调 render(pose)）──
  let lastWidth, lastHeight, lastPerspective, cameraPose;
  function placeCamera(pose) {
    const {width,height,perspective,originX,originY,x,y,z,yaw,pitch} = pose;
    if (lastWidth !== width || lastHeight !== height) {
      renderer.setSize(width,height,false);
      lastWidth = width;
      lastHeight = height;
      lastPerspective = undefined;
    }
    if (lastPerspective !== perspective) {
      camera.aspect = width/height;
      camera.fov = 2*Math.atan(height/(2*perspective))*180/Math.PI;
      camera.updateProjectionMatrix();
      camera.projectionMatrix.elements[8] = 1-2*originX/width;
      camera.projectionMatrix.elements[9] = 2*originY/height-1;
      camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
      lastPerspective = perspective;
    }
    camera.position.set(x,-y,-z);
    const horizontal = Math.cos(pitch);
    camera.lookAt(x+Math.sin(yaw)*horizontal,-y-Math.sin(pitch),-z-Math.cos(yaw)*horizontal);
    camera.updateMatrixWorld();
    mouse.up.set(0,1,0).applyQuaternion(camera.quaternion);
    camera.getWorldDirection(mouse.toCam).negate();
  }

  // ── 鼠标：整页的 pointermove；在画布范围里才算“在画面里”，射线压到企鹅身上就是碰到了 ──
  const lifecycle = new AbortController();
  const ray = new Raycaster(), ndc = new Vector2();
  const mouse = {in:false, hit:false, hitPt:new Vector3(), ndcX:0, ray:ray.ray, camera, up:new Vector3(), toCam:new Vector3()};
  let pointer = null;
  addEventListener('pointermove', event => { pointer = {x:event.clientX, y:event.clientY}; wake(); }, {passive:true, signal:lifecycle.signal});
  document.documentElement.addEventListener('pointerleave', () => { pointer = null; }, {signal:lifecycle.signal});
  function senseMouse() {
    mouse.in = mouse.hit = false;
    if (!pointer || !cameraPose || canvas.style.visibility === 'hidden') return;
    const rect = canvas.getBoundingClientRect();
    const x = (pointer.x-rect.left)/rect.width, y = (pointer.y-rect.top)/rect.height;
    if (x < 0 || y < 0 || x > 1 || y > 1) return;
    mouse.in = true;
    ndc.set(x*2-1, 1-y*2);
    mouse.ndcX = ndc.x;
    ray.setFromCamera(ndc, camera);
    const hit = ray.intersectObjects(meshes, false)[0];
    if (hit) { mouse.hit = true; mouse.hitPt.copy(hit.point); }
  }

  // ── 走路 / 跑：先原地转向要去的方向，再迈步（模型里的“普通走” / “快走”）；到了回到静止，转向该朝的方向 ──
  let walk, watching = false, watchAt, glance = 0, glanceFrom = 0, glanceClock = 0;
  const aimRay = new Raycaster(), aimNdc = new Vector2();
  p.acts.fast.timeScale = RUN_RATE;
  if (p.acts.walk) p.acts.walk.timeScale = WALK_RATE;
  function arrive() {
    if (!walk) return;
    const {done} = walk;
    walk = undefined;
    p.goal = null;
    toAct(p,'rest',.3);
    done();
  }
  // 走到片场里某一点附近（最多走 reach 个单位）并转向它；不给目标就走回原位。gait = 'run' 是跑过去。走完时 resolve
  function point(target,animate,reach = 34,gait = 'walk') {
    arrive();
    watching = false;
    const x = target ? target.x-anchor.x : 0;
    const z = target ? anchor.z-target.z : 0;
    const distance = Math.hypot(x,z);
    const part = distance ? Math.min(reach,distance)/distance : 0;
    const destination = new Vector3(x*part,0,z*part);
    const heading = target ? Math.atan2(x,z) : HOME;
    if (!animate || reduced.matches) {
      walker.position.copy(destination);
      p.yaw0 = p.yawNow = heading;
      p.g.rotation.y = heading;
      wake(true);
      return Promise.resolve();
    }
    p.yaw0 = heading;
    return new Promise(done => {
      walk = {destination, done, going:false, run:gait === 'run'};
      p.goal = destination;
      wake();
    });
  }
  // 看片：at() 给出影片中心在页面上的位置（clientX / Y）。身子转过去、抬头看着它；表情先开心一下
  function watch(on = true, at) {
    watchAt = on ? at : undefined;
    if (on === watching) return;
    watching = on;
    glance = 0; glanceFrom = 0; glanceClock = 0;
    if (on) face(p,'happy',1.2);
    wake();
  }

  // ── 每帧：只在片场看得见时跑 ──
  let frame = 0, previous, visible = true, live = true;
  const seen = new IntersectionObserver(([entry]) => { visible = entry.isIntersecting; wake(); });
  seen.observe(canvas);
  document.addEventListener('visibilitychange', () => wake(), {signal:lifecycle.signal});
  function wake(now = false) {
    if (!live) return;
    if (now && cameraPose && !frame) { step(performance.now()); return; }
    if (!frame && visible && !document.hidden && cameraPose) { previous = undefined; frame = requestAnimationFrame(step); }
  }
  function step(now) {
    frame = 0;
    const dt = previous === undefined ? 1/60 : Math.min(.05,(now-previous)/1000);
    previous = now;
    placeCamera(cameraPose);
    senseMouse();
    let want = p.yaw0, look = 0, pitch = 0;
    if (walk) {
      const to = walk.destination.clone().sub(walker.position);
      to.y = 0;
      const left = to.length();
      if (left < .5) {
        walker.position.copy(walk.destination);
        arrive();
      } else {
        want = Math.atan2(to.x,to.z);
        // 跑的时候转得快一些、差不多对准就起跑
        if (!walk.going && Math.abs(angD(want,p.yawNow)) < (walk.run ? .35 : .15)) { walk.going = true; toAct(p,walk.run ? 'fast' : 'walk',.15); }
        if (walk.going) walker.position.addScaledVector(to.normalize(),Math.min(left,(walk.run ? RUN : PACE)*scale*dt));
      }
    } else if (watching) {
      // 对着影片中心：那一点在画面上的位置换成一条视线，按看鼠标的算法得出身子的朝向和抬头的角度
      const spot = watchAt?.();
      if (spot) {
        const rect = canvas.getBoundingClientRect();
        aimNdc.set((spot.x-rect.left)/rect.width*2-1, 1-(spot.y-rect.top)/rect.height*2);
        aimRay.setFromCamera(aimNdc, camera);
        const aim = aimAt(p, aimRay.ray, mouse.up, mouse.toCam, WATCH_UP);
        p.yaw0 = aim.yaw;
        pitch = aim.pitch;
      }
      glanceClock += dt;
      let [to,take,hold] = SWAY[glance%SWAY.length];
      if (glanceClock >= take+hold) { glanceFrom = to; glance++; glanceClock = 0; [to,take,hold] = SWAY[glance%SWAY.length]; }
      const time = Math.min(1,glanceClock/take);
      want = p.yaw0+glanceFrom+(to-glanceFrom)*time*time*(3-2*time);
      look = 1;
    }
    stepMiaomiao(p,{dt, now, reduced:reduced.matches, want, look, pitch, idle:!watching, turn:walk ? (walk.run ? 14 : 9) : 6, mouse});
    renderer.render(scene,camera);
    if (visible && !document.hidden) frame = requestAnimationFrame(step);
  }

  // 片场换镜头时调：记下镜头；看得见就在下一帧画（已经在跑就不用管），看不见就先画一帧
  function render(pose) {
    cameraPose = pose;
    if (frame) return;
    if (visible && !document.hidden) wake();
    else { placeCamera(pose); renderer.render(scene,camera); }
  }
  function dispose() {
    live = false;
    cancelAnimationFrame(frame);
    frame = 0;
    arrive();
    lifecycle.abort();
    seen.disconnect();
    for (const material of own.values()) material.dispose();
    for (const mesh of [castShadow, contactShadow, pool]) {
      mesh.geometry.dispose();
      mesh.material.map?.dispose();
      mesh.material.dispose();
    }
    renderer.dispose();
    canvas.hidden = true;
  }
  // 调试用（只在 ?tune=1 时）：企鹅本身、头在屏幕上的位置（往上 dy 个模型高度）
  if (new URLSearchParams(location.search).get('tune') === '1') window.__mascot = {p, scr:(dy = 0) => {
    const v = p.head.getWorldPosition(new Vector3()); v.y += dy*scale; v.project(camera);
    const r = canvas.getBoundingClientRect(); return [r.left+(v.x+1)/2*r.width, r.top+(1-v.y)/2*r.height];
  }, box:() => {      // 企鹅在页面上占的左右范围
    const b = new Box3().setFromObject(p.model), r = canvas.getBoundingClientRect(); let lo = 1e9, hi = -1e9;
    for (let i = 0; i < 8; i++) { const v = new Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).project(camera); const x = r.left+(v.x+1)/2*r.width; lo = Math.min(lo, x); hi = Math.max(hi, x); }
    return [lo, hi];
  }};
  return {render,point,watch,dispose};
}
