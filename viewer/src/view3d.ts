// Draws Topology and Plant 3D with three.js from the plain scene description in scene.ts.
import * as THREE from "three";
import { MapControls } from "three/examples/jsm/controls/MapControls.js";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";
import { buildScene, SHEET_W, type Node } from "./scene";

const COLORS = {
  ink: 0x15171c, equipment: 0xc9c3b6, vessel: 0xd8d2c4, valve: 0x4f6d8a, part: 0x8f8b80,
  field: 0x5b84b8, room: 0x8b78c8, pipe: 0x6f7480, changed: 0xd23f31, selected: 0x2358d4, removed: 0x9aa0a8,
  flow: 0x2f7fd8, partial: 0x8db6e6, dry: 0xb9b6ae, flowDot: 0xdff0ff, closed: 0xb43c32,
};
const SHEET_CSS = "<style>.ink,.pipe{fill:none;stroke:#15171c;stroke-width:.9}text{fill:#15171c;font-family:monospace}" +
  "g[data-new] .ink{stroke:#d23f31;stroke-width:2}</style>";

export type PlayView = { lineFlow: Map<string, string>; closed: Set<string> };

export type View3D = {
  show(mode: "topology" | "plant", sheet: any, opts: { svg: string; image?: string; aspect: number; changed: Set<string>;
    removed: any[]; selection: string[]; play?: PlayView | null }): void;
  hide(): void;
  focus(uid: string): boolean;
};

export function createView3D(host: HTMLElement, onPick: (uid: string | null, add: boolean) => void): View3D {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.domElement.setAttribute("data-testid", "three-canvas");
  host.appendChild(renderer.domElement);
  const labels = new CSS2DRenderer();
  labels.domElement.className = "labels3d";
  host.appendChild(labels.domElement);
  const camera = new THREE.PerspectiveCamera(40, 1, 0.5, 4000);
  // map-style: drag moves around, right-drag or Ctrl/Shift-drag rotates, scroll zooms
  const controls = new MapControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.screenSpacePanning = false; // move across the floor, not up into the sky
  controls.maxPolarAngle = Math.PI / 2 - 0.05; // never look from below the floor
  const showTarget = () => (host.dataset.target = controls.target.toArray().map((v) => v.toFixed(1)).join(","));
  controls.addEventListener("change", showTarget);
  let scene = new THREE.Scene();
  let running = false;
  let key = "";

  const resize = () => {
    const r = host.getBoundingClientRect();
    if (!r.width || !r.height) return;
    renderer.setSize(r.width, r.height, false);
    labels.setSize(r.width, r.height);
    camera.aspect = r.width / r.height;
    camera.updateProjectionMatrix();
  };
  new ResizeObserver(resize).observe(host);

  function frame(aspect: number) {
    // distance at which the whole sheet (120 wide, 120*aspect deep) fits the canvas, seen from 55° above
    const vfov = (camera.fov * Math.PI) / 180;
    const hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
    const dist = Math.max(SHEET_W / 2 / Math.tan(hfov / 2), (SHEET_W * aspect) / 2 / Math.tan(vfov / 2)) * 1.08;
    const tilt = (55 * Math.PI) / 180;
    camera.position.set(0, dist * Math.sin(tilt), dist * Math.cos(tilt));
    controls.target.set(0, 0, 0);
    controls.update();
    showTarget();
  }

  let flowMarkers: { mesh: THREE.Mesh; curve: THREE.CurvePath<THREE.Vector3>; offset: number; length: number }[] = [];
  const loop = () => {
    if (!running) return;
    const t = performance.now() / 1000;
    for (const m of flowMarkers) { // flow markers travel along their pipe at a steady speed
      const u = ((t * 6) / m.length + m.offset) % 1;
      m.mesh.position.copy(m.curve.getPointAt(u));
    }
    controls.update();
    renderer.render(scene, camera);
    labels.render(scene, camera);
    requestAnimationFrame(loop);
  };

  const mat = (c: number, extra: Partial<THREE.MeshStandardMaterialParameters> = {}) =>
    new THREE.MeshStandardMaterial({ color: c, roughness: 0.55, metalness: 0.05, ...extra });

  function floor(svg: string, image: string | undefined, aspect: number, opacity: number): THREE.Mesh {
    const W = SHEET_W, H = SHEET_W * aspect;
    const m = new THREE.MeshBasicMaterial({ color: 0xfbfaf6, transparent: true, opacity: Math.max(opacity, 0.9) });
    const plane = new THREE.Mesh(new THREE.PlaneGeometry(W, H), m);
    plane.rotation.x = -Math.PI / 2;
    const src = image && !/\.pdf$/i.test(image) ? image
      : svg ? URL.createObjectURL(new Blob([svg.replace(/(<svg[^>]*>)/, `$1${SHEET_CSS}`)], { type: "image/svg+xml" }))
      : "";
    if (src) {
      const img = new Image();
      img.onload = () => {
        const cv = document.createElement("canvas");
        cv.width = 2400;
        cv.height = Math.round(2400 * aspect);
        const ctx = cv.getContext("2d")!;
        ctx.fillStyle = "#fbfaf6";
        ctx.fillRect(0, 0, cv.width, cv.height);
        ctx.drawImage(img, 0, 0, cv.width, cv.height);
        const tex = new THREE.CanvasTexture(cv);
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.anisotropy = 8;
        m.map = tex;
        m.color.set(0xffffff);
        m.opacity = opacity;
        m.needsUpdate = true;
        if (src.startsWith("blob:")) URL.revokeObjectURL(src);
      };
      img.src = src;
    }
    return plane;
  }

  function colourOf(n: Node, base: number, selection: Set<string>): number {
    if (selection.has(n.uid)) return COLORS.selected;
    return n.state === "changed" ? COLORS.changed : base;
  }

  function label(obj: THREE.Object3D, text: string | undefined, y: number, state: string, always = false) {
    if (!text || !(always || state !== "normal")) return;
    const el = document.createElement("div");
    el.className = "lbl3d" + (state === "normal" ? "" : ` ${state}`);
    el.textContent = text;
    const l = new CSS2DObject(el);
    l.position.set(0, y, 0);
    obj.add(l);
  }

  function build(mode: "topology" | "plant", nodes: Node[], selection: Set<string>, play: PlayView | null): THREE.Group {
    const g = new THREE.Group();
    flowMarkers = [];
    for (const n of nodes) {
      let obj: THREE.Object3D;
      const c = (base: number) => mat(colourOf(n, base, selection));
      const st = selection.has(n.uid) && n.state === "normal" ? "selected" : n.state; // label shown when not "normal"
      switch (n.shape) {
        case "tube": {
          const path = new THREE.CurvePath<THREE.Vector3>();
          const pts = n.points!.map((p) => new THREE.Vector3(p[0], p[1], p[2]));
          for (let i = 0; i < pts.length - 1; i++) path.add(new THREE.LineCurve3(pts[i], pts[i + 1]));
          const flow = play?.lineFlow.get(n.uid);
          const pipeColour = !play ? COLORS.pipe : flow === "full" ? COLORS.flow : flow === "partial" ? COLORS.partial : COLORS.dry;
          obj = new THREE.Mesh(new THREE.TubeGeometry(path, Math.max(8, pts.length * 8), n.radius!, 8, false),
            c(pipeColour));
          if (play && flow && flow !== "none") {
            const length = path.getLength();
            const count = Math.max(1, Math.round(length / 12));
            for (let k = 0; k < count; k++) {
              const dot = new THREE.Mesh(new THREE.SphereGeometry(n.radius! * 1.9, 10, 8),
                new THREE.MeshBasicMaterial({ color: COLORS.flowDot }));
              flowMarkers.push({ mesh: dot, curve: path, offset: k / count, length });
              g.add(dot);
            }
          }
          break;
        }
        case "dashed": {
          const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints(
            n.points!.map((p) => new THREE.Vector3(p[0], p[1], p[2]))),
            new THREE.LineDashedMaterial({ color: colourOf(n, COLORS.field, selection), dashSize: 0.8, gapSize: 0.5 }));
          line.computeLineDistances();
          obj = line;
          break;
        }
        case "cube":
          obj = new THREE.Mesh(new THREE.BoxGeometry(2.6, 2.6, 2.6), c(COLORS.equipment));
          label(obj, n.label, 2.4, st, true);
          break;
        case "octahedron":
          obj = new THREE.Mesh(new THREE.OctahedronGeometry(1), c(play?.closed.has(n.uid) ? COLORS.closed : COLORS.part));
          break;
        case "sphere":
          obj = new THREE.Mesh(new THREE.SphereGeometry(mode === "plant" ? 0.6 : 1, 18, 12),
            c(mode === "plant" ? COLORS.part : COLORS.field));
          if (mode === "topology") label(obj, n.label, 1.8, st);
          break;
        case "vessel": {
          const r = Math.max(n.r!, 1);
          const grp = new THREE.Group();
          const m = c(COLORS.vessel);
          const body = new THREE.Mesh(new THREE.CylinderGeometry(r, r, r * 1.6, 40), m);
          body.position.y = r * 2;
          const dome = new THREE.Mesh(new THREE.SphereGeometry(r, 40, 16, 0, Math.PI * 2, 0, Math.PI / 2), m);
          dome.position.y = r * 2.8;
          const cone = new THREE.Mesh(new THREE.ConeGeometry(r, r * 0.9, 40), m);
          cone.rotation.x = Math.PI;
          cone.position.y = r * 0.75;
          grp.add(body, dome, cone);
          for (const a of [0, 2.1, 4.2]) {
            const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.25, r * 1.3), mat(0x8f8b80));
            leg.position.set(Math.cos(a) * r * 0.85, r * 0.65, Math.sin(a) * r * 0.85);
            grp.add(leg);
          }
          obj = grp;
          label(obj, n.label, r * 3.9, st, true);
          break;
        }
        case "pump": {
          const r = Math.max(Math.min(n.w!, n.d!) * 0.35, 0.8);
          obj = new THREE.Mesh(new THREE.CylinderGeometry(r, r, r * 2.2, 24), c(COLORS.equipment));
          obj.rotation.z = Math.PI / 2;
          obj.position.y = r;
          label(obj, n.label, r * 1.8, st, true);
          break;
        }
        case "motor":
          obj = new THREE.Mesh(new THREE.CylinderGeometry(0.7, 0.7, 1.8, 20), c(0x6f7f8f));
          obj.rotation.z = Math.PI / 2;
          break;
        case "conveyor":
          obj = new THREE.Mesh(new THREE.BoxGeometry(Math.max(n.w!, 1), 1.2, Math.max(n.d! * 0.5, 1.2)),
            c(COLORS.equipment));
          label(obj, n.label, 1.5, st, true);
          break;
        case "valve": {
          const grp = new THREE.Group();
          const m = c(play?.closed.has(n.uid) ? COLORS.closed : COLORS.valve);
          for (const s of [-1, 1]) {
            const k = new THREE.Mesh(new THREE.ConeGeometry(0.55, 1, 16), m);
            k.rotation.z = (s * Math.PI) / 2;
            k.position.x = s * 0.5;
            grp.add(k);
          }
          const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 1.2), m);
          stem.position.y = 0.7;
          const wheel = new THREE.Mesh(new THREE.TorusGeometry(0.45, 0.08, 8, 20), m);
          wheel.rotation.x = Math.PI / 2;
          wheel.position.y = 1.3;
          grp.add(stem, wheel);
          obj = grp;
          label(obj, n.label, 2, st);
          break;
        }
        case "instrument-field":
        case "instrument-room": {
          const grp = new THREE.Group();
          const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 6), mat(0x9a958a));
          pole.position.y = 3;
          const head = new THREE.Mesh(n.shape === "instrument-room" ? new THREE.BoxGeometry(1.4, 1.4, 1.4)
            : new THREE.SphereGeometry(0.75, 18, 12), c(n.shape === "instrument-room" ? COLORS.room : COLORS.field));
          head.position.y = 6.4;
          grp.add(pole, head);
          obj = grp;
          label(obj, n.label, 7.6, st);
          break;
        }
        case "ghost": {
          obj = new THREE.Mesh(new THREE.BoxGeometry(Math.max(n.w!, 1), 2.4, Math.max(n.d!, 1)),
            new THREE.MeshBasicMaterial({ color: COLORS.removed, wireframe: true, transparent: true, opacity: 0.6 }));
          label(obj, n.label, 2, "removed");
          break;
        }
        default: // box: other equipment
          obj = new THREE.Mesh(new THREE.BoxGeometry(Math.max(n.w!, 2), 2.4, Math.max(n.d!, 2)), c(COLORS.equipment));
          obj.position.y = 1.2;
          label(obj, n.label, 2, st, true);
      }
      if (n.shape !== "tube" && n.shape !== "dashed") obj.position.set(n.x, obj.position.y + n.y, n.z);
      obj.userData.uid = n.uid;
      obj.traverse((o) => (o.userData.uid = n.uid));
      g.add(obj);
    }
    return g;
  }

  // picking
  const ray = new THREE.Raycaster();
  const mouse = new THREE.Vector2();
  let down: { x: number; y: number } | null = null;
  renderer.domElement.addEventListener("pointerdown", (e) => (down = { x: e.clientX, y: e.clientY }));
  renderer.domElement.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
    const r = renderer.domElement.getBoundingClientRect();
    mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(mouse, camera);
    const hit = ray.intersectObjects(scene.children, true).find((h) => h.object.userData.uid);
    onPick(hit ? hit.object.userData.uid : null, e.shiftKey);
  });

  return {
    show(mode, sheet, o) {
      const nodes = buildScene(sheet, { mode, aspect: o.aspect, changed: o.changed, removed: o.removed });
      const selection = new Set(o.selection);
      const next = new THREE.Scene();
      next.add(new THREE.HemisphereLight(0xffffff, 0x8a8a8a, mode === "plant" ? 1.6 : 2));
      if (mode === "plant") {
        const sun = new THREE.DirectionalLight(0xffffff, 1.6);
        sun.position.set(40, 90, 60);
        next.add(sun);
      }
      next.add(floor(o.svg, o.image, o.aspect, mode === "plant" ? 0.18 : 0.55));
      next.add(build(mode, nodes, selection, o.play || null));
      // clear old labels before swapping scenes
      scene.traverse((obj) => { if (obj instanceof CSS2DObject) obj.element.remove(); });
      scene = next;
      host.dataset.objects = String(nodes.length);
      host.dataset.changed = String(nodes.filter((n) => n.state === "changed").length);
      host.dataset.removed = String(nodes.filter((n) => n.state === "removed").length);
      const viewKey = `${mode}:${sheet.sheet.uid}`;
      resize();
      if (viewKey !== key) { // new view: frame the whole sheet; same view: keep the user's camera
        key = viewKey;
        frame(o.aspect);
      }
      if (!running) {
        running = true;
        loop();
      }
    },
    hide() {
      running = false;
      key = "";
    },
    focus(uid) {
      let target: THREE.Object3D | null = null;
      scene.traverse((o) => { if (!target && o.userData.uid === uid && o.parent?.userData.uid !== uid) target = o; });
      if (!target) return false;
      const box = new THREE.Box3().setFromObject(target);
      const c = box.getCenter(new THREE.Vector3());
      const size = Math.max(box.getSize(new THREE.Vector3()).length(), 4);
      const dir = camera.position.clone().sub(controls.target).normalize();
      controls.target.copy(c);
      camera.position.copy(c.clone().add(dir.multiplyScalar(size * 3.5)));
      controls.update();
      return true;
    },
  };
}
