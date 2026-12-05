// Offline support for the installed app. Network first (so a rebuild is always picked up when online),
// falling back to the last copy seen. Large models are cached the first time they are opened.
const CACHE = "prince-viewer-v1";
const SHELL = ["./", "./index.html", "./manifest.json", "./manifest.webmanifest",
  "./vendor/three/three.module.js", "./vendor/three/addons/controls/OrbitControls.js",
  "./vendor/three/addons/controls/PointerLockControls.js", "./vendor/three/addons/loaders/GLTFLoader.js",
  "./vendor/three/addons/utils/BufferGeometryUtils.js", "./vendor/three/addons/loaders/RGBELoader.js", "./icons/icon-192.png", "../out/Prince_Residence.glb"];

self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => Promise.allSettled(SHELL.map(u => c.add(u)))).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", e => {
  const req = e.request;
  if (req.method !== "GET" || new URL(req.url).origin !== location.origin) return;
  // downloads (.3dm / .zip) go straight to the network, not into the cache
  if (/\.(3dm|zip)$/i.test(new URL(req.url).pathname)) return;
  e.respondWith(fetch(req).then(res => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); }
    return res;
  }).catch(() => caches.match(req, { ignoreSearch: true })));
});
