const CACHE_NAME = 'vtu-mtech-ds-static-v3';
const STATIC_ASSETS = ['/static/css/app.css','/static/js/app.js','/static/manifest.webmanifest','/static/icons/icon.svg','/static/data/branches.json','/static/data/colleges.json','/static/data/courses.json'];
self.addEventListener('install', event => event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(STATIC_ASSETS)).then(() => self.skipWaiting())));
self.addEventListener('activate', event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key)))).then(() => self.clients.claim())));
self.addEventListener('fetch', event => {
  const request=event.request, url=new URL(request.url);
  if(request.method!=='GET' || url.origin!==location.origin) return;
  // Never cache authenticated HTML, redirects, or admin/student pages.
  if(request.mode==='navigate' || !url.pathname.startsWith('/static/')) return;
  event.respondWith(fetch(request).then(response=>{
    if(response.ok){const copy=response.clone();caches.open(CACHE_NAME).then(cache=>cache.put(request,copy));}
    return response;
  }).catch(()=>caches.match(request)));
});
