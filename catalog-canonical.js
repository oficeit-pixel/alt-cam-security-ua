// The catalog URL is the canonical for all of its UI states (search, filters,
// cart, and product preselection). Dedicated static /products/<id>/ pages are
// separately indexable and self-canonical. Never change the URL or cart state.
(function(root){
  function canonicalPath(){return '/catalog.html';}
  if(typeof module!=='undefined')module.exports={canonicalPath};
  if(!root.document)return;
  // Retain this hook for older cached catalog bundles, but keep server-rendered
  // and rendered canonicals identical, even when the full catalog is delayed.
  root.AltcamUpdateCanonical = function(){
    const url='https://alt-cam.net.ua'+canonicalPath();
    let link=root.document.querySelector('link[rel="canonical"]');
    if(!link){link=root.document.createElement('link');link.rel='canonical';root.document.head.append(link);}
    link.href=url;
    const og=root.document.querySelector('meta[property="og:url"]');if(og)og.content=url;
  };
  root.AltcamUpdateCanonical();
})(typeof window==='undefined'?globalThis:window);
