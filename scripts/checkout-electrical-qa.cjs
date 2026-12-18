// Runs the published checkout build in Chromium; all network traffic is intercepted.
const {chromium}=require('playwright');
const path=require('node:path');
const assert=require('node:assert/strict');

(async()=>{
  const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||undefined});
  try {
    for(const viewport of [{width:390,height:844},{width:1440,height:900}]){
      for(const scenario of ['electrical','electrical-off','camera','mixed','remove-electrical']){
        const context=await browser.newContext({viewport,reducedMotion:'reduce'});
        try {
          const posted=[],errors=[],origin='http://checkout.test',base=path.resolve('_site');
          const electrical='yugtorg-40769',camera='viatec-18470';
          const ids=scenario==='camera'?[camera]:scenario==='mixed'||scenario==='remove-electrical'?[electrical,camera]:[electrical];
          await context.addInitScript(ids=>{
            localStorage.setItem('altcam-cart',JSON.stringify(ids.map(id=>({id,type:'product',quantity:1}))));
            // Verify remembered CCTV settings never charge a pure electrical cart.
            localStorage.setItem('altcam-installation',JSON.stringify({enabled:true,indoor:2,outdoor:0,nvr:false,mobile:false}));
          },ids);
          await context.route('**/*',async route=>{
            const u=new URL(route.request().url());
            if(u.pathname==='/api/lead'){
              posted.push(route.request().postDataJSON());
              return route.fulfill({json:{ok:true,order_number:'QA-OFFLINE'}});
            }
            if(u.origin!==origin){
              return route.fulfill({body:u.pathname==='/api/catalog/prices'?'{}':'',contentType:u.pathname.endsWith('.css')?'text/css':'application/json'});
            }
            const target=path.resolve(base,'.'+decodeURIComponent(u.pathname));
            if(!target.startsWith(base+path.sep))return route.abort();
            try{await route.fulfill({path:target});}catch{await route.fulfill({status:404,body:''});}
          });
          const page=await context.newPage();
          page.on('pageerror',e=>errors.push(e.message));
          await page.goto(origin+'/catalog.html#cart',{waitUntil:'networkidle'});
          const electricalOption=page.locator('#needs-electrical-installation'),cameraOption=page.locator('#needs-installation');
          await page.waitForFunction(()=>document.querySelectorAll('.cart-item').length===document.querySelector('#cart-count').textContent*1);
          assert.equal(await page.locator('.cart-item').count(),ids.length);
          assert.equal(await electricalOption.isVisible(),ids.includes(electrical));
          assert.equal(await page.locator('#install-estimate').isVisible(),ids.includes(camera));
          assert.equal(await cameraOption.isVisible(),ids.includes(camera));
          const total=await page.locator('#cart-total').textContent();
          if(!ids.includes(camera))assert.equal(total,await page.locator('#cart-equipment').textContent());
          if(ids.includes(electrical)){
            assert.equal(await electricalOption.isChecked(),false);
            if(scenario!=='electrical-off'){
              await electricalOption.check();
              assert.equal(await page.locator('#cart-total').textContent(),total,'electrical labor is not charged');
            }
          }
          if(scenario==='remove-electrical'){
            await page.locator('[data-remove="'+electrical+'"]').click();
            assert.equal(await electricalOption.isVisible(),false);
            assert.equal(await electricalOption.isChecked(),false);
            assert.equal(await page.locator('.cart-item').count(),1);
          }
          assert(await page.locator('.cart-panel').evaluate(el=>el.scrollWidth<=el.clientWidth+1),'cart fits viewport');
          await page.locator('#order-name').fill('Замовлення QA');
          await page.locator('#order-phone').fill('0630000000');
          await page.locator('#order-comment').fill('Примітка клієнта');
          await page.locator('[name="delivery"][value="pickup"]').check();
          await page.locator('#cart-order').click();
          await page.getByText(/QA-OFFLINE/).waitFor();
          assert.equal(posted.length,1);
          const order=posted[0],selectElectrical=['electrical','mixed'].includes(scenario);
          assert.equal(Object.hasOwn(order.delivery,'electrical_installation_requested'),selectElectrical);
          if(selectElectrical)assert.equal(order.delivery.electrical_installation_requested,true);
          assert.equal(order.needs_installation,ids.includes(camera));
          if(ids.includes(camera))assert.equal(order.installation.indoor,2);
          else {
            assert.equal(order.installation,null);
            assert.equal(order.delivery.comment,'Примітка клієнта');
          }
          assert.deepEqual(errors,[]);
          console.log(viewport.width+'px '+scenario+' OK');
        } finally {await context.close();}
      }
    }
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
