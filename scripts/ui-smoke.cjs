/* Requires Playwright and the local mock fixture from ui-test-server.py. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');

(async () => {
  const browser = await chromium.launch({ executablePath:process.env.CHROMIUM_PATH || (fs.existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined), headless:true, args:['--no-sandbox'] });
  try {
    const loginContext = await browser.newContext({viewport:{width:390,height:844}});
    const loginPage = await loginContext.newPage();
    await loginPage.goto('http://127.0.0.1:8765/login');
    await loginPage.locator('.auth-card').waitFor();
    for (const width of [320, 822, 1280]) {
      await loginPage.setViewportSize({width,height:800});
      const card = await loginPage.locator('.auth-card').boundingBox();
      assert.ok(card.x >= 0 && card.x + card.width <= width, `Login card overflows viewport at ${width}px`);
      for (const selector of ['#username', '#password', '#loginButton']) {
        const bounds = await loginPage.locator(selector).boundingBox();
        assert.ok(bounds.x >= card.x && bounds.x + bounds.width <= card.x + card.width,
          `${selector} overflows login card at ${width}px`);
      }
    }
    await loginPage.setViewportSize({width:390,height:844});
    const contrast = await loginPage.evaluate(() => {
      function luminance(color) {
        const channels = color.match(/[\d.]+/g).slice(0,3).map(Number).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
        return channels[0]*.2126+channels[1]*.7152+channels[2]*.0722;
      }
      return [...document.querySelectorAll('.auth-card h2,.auth-card label,.auth-card .subtle,.auth-card .kicker,.auth-card input,.auth-card button')].map(node=>{
        let parent=node;
        while(getComputedStyle(parent).backgroundColor==='rgba(0, 0, 0, 0)') parent=parent.parentElement;
        const a=luminance(getComputedStyle(node).color), b=luminance(getComputedStyle(parent).backgroundColor);
        return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
      });
    });
    assert.ok(contrast.every(ratio=>ratio>=4.5),'Login text contrast below 4.5:1');
    if(process.env.PIXELDOCK_UI_ARTIFACTS) {
      fs.mkdirSync(process.env.PIXELDOCK_UI_ARTIFACTS,{recursive:true});
      await loginPage.screenshot({path:path.join(process.env.PIXELDOCK_UI_ARTIFACTS,'login-mobile.png'),fullPage:true});
    }
    await loginContext.close();
    const context = await browser.newContext({ viewport:{width:1280,height:900} });
    const base = 'http://127.0.0.1:8765';
    const response = await context.request.post(base + '/api/auth/login', {data:{username:'admin',password:'local-ui-test-only'}});
    assert.equal(response.status(),200);
    const token = (await response.json()).access_token, headers = {Authorization:`Bearer ${token}`};
    const metrics = await (await context.request.get(base + '/api/debug/led/metrics',{headers})).json();
    assert.equal(metrics.result.transport,'mock','Refusing UI test against real hardware');
    // Keep fixture setup independent of the real wall clock and earlier smoke runs.
    await context.request.post(base+'/api/time-stage/sleep',{headers,data:{mode:'auto'}});
    const initialStage=await(await context.request.get(base+'/api/time-stage',{headers})).json();
    initialStage.config.sleep.enabled=false;
    assert.equal((await context.request.put(base+'/api/time-stage',{headers:{...headers,'If-Match':initialStage.revision},data:initialStage.config})).status(),200);
    await context.addInitScript(value => localStorage.setItem('token',value), token);
    const page = await context.newPage(), errors = [], suffix = Date.now();
    const clockName = 'UI Text ' + suffix, spriteName = 'UI Sprite ' + suffix;
    page.on('pageerror', error => errors.push(error.message));
    async function screenshot(name) {
      if (!process.env.PIXELDOCK_UI_ARTIFACTS) return;
      fs.mkdirSync(process.env.PIXELDOCK_UI_ARTIFACTS,{recursive:true});
      await page.screenshot({path:path.join(process.env.PIXELDOCK_UI_ARTIFACTS,name + '.png'),fullPage:true});
    }
    await page.goto(base + '/');
    await page.locator('.mini-item').first().waitFor();
    await page.getByRole('button',{name:'Adjust LED brightness'}).click();
    await page.locator('#brightnessNumber:not([disabled])').waitFor();
    await page.locator('[data-brightness="3"]').click();
    await page.locator('#brightnessState').filter({hasText:/^Saved\.$/}).waitFor();
    await page.locator('#brightnessPlus').click();
    await page.locator('#brightnessState').filter({hasText:/^Saved\.$/}).waitFor();
    assert.equal(await page.locator('#brightnessNumber').inputValue(),'4');
    await page.locator('#brightnessNumber').fill('0');
    await page.locator('#brightnessNumber').blur();
    await page.locator('#brightnessState').filter({hasText:/^Saved\.$/}).waitFor();
    assert.equal((await (await context.request.get(base+'/api/display/brightness',{headers})).json()).brightness,0);
    await page.getByRole('button',{name:'Close brightness'}).click();
    await screenshot('dashboard-desktop');
    const activeRows = (await (await context.request.get(base + '/api/modules', {headers})).json()).filter(row => row.enabled);
    await page.evaluate(([current, next]) => {
      window.dispatchEvent(new CustomEvent('pixeldock-status', {detail:{
        display:{last_source:'module', playlist:{current, next, duration_s:15, elapsed_s:2}},
        live_data:{btc_eur:50000, btc_trend:'down'},
      }}));
    }, [activeRows[0].id, activeRows[2].id]);
    assert.equal(await page.locator('#nowNext').textContent(), `Next in playlist: ${activeRows[2].name}`);
    assert.match(await page.locator('#btcMeta').textContent(), /falling/);
    const library = async () => (await context.request.get(base + '/api/assets', {headers})).json();
    const beforeClip = await library();
    await page.setViewportSize({width:375,height:812});
    await page.locator('#recordGif').click();
    assert.ok(await page.locator('#recordGif').isDisabled());
    await page.locator('#clipPreview').waitFor();
    assert.deepEqual(await library(), beforeClip, 'Recording must not save an asset automatically');
    const [downloaded] = await Promise.all([page.waitForEvent('download'), page.locator('#downloadGif').click()]);
    const clip = fs.readFileSync(await downloaded.path());
    assert.equal(clip.toString('ascii', 0, 6), 'GIF89a');
    assert.deepEqual([clip.readUInt16LE(6), clip.readUInt16LE(8)], [320, 80]);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Recording controls overflow');
    assert.ok(await page.evaluate(() => document.querySelector('#saveGif').getBoundingClientRect().bottom <=
      document.querySelector('.tabbar').getBoundingClientRect().top), 'Recording controls obscured by tab bar');
    if (process.env.PIXELDOCK_UI_ARTIFACTS) {
      await page.screenshot({path:path.join(process.env.PIXELDOCK_UI_ARTIFACTS,'recording-mobile.png')});
    }
    await page.locator('#saveGif').click();
    await page.locator('#editorState').filter({hasText:'5000 ms per loop'}).waitFor();
    assert.equal(await page.locator('#spriteName').inputValue(), downloaded.suggestedFilename().slice(0, -4));
    assert.equal((await library()).length, beforeClip.length + 1);
    await page.setViewportSize({width:1280,height:900});
    await page.goto(base + '/modules');
    const first = page.locator('.module-card').first();
    await first.locator('summary').first().click();
    await first.locator('input[name="priority_every"]').fill('30');
    await first.getByRole('button',{name:'Save',exact:true}).click();
    await first.locator('.save-state').filter({hasText:'Saved'}).waitFor();
    const firstId = await first.getAttribute('data-id');
    const firstRow = (await (await context.request.get(base + '/api/modules', {headers})).json())
      .find(row => String(row.id) === firstId);
    const otherTab = {...firstRow, settings:{...firstRow.settings, fixture_marker:'other tab'}};
    assert.equal((await context.request.put(`${base}/api/modules/${firstId}`, {headers,data:otherTab})).status(), 200);
    const toggle = first.getByRole('checkbox', {name:'Active', exact:true});
    const toggled = page.waitForResponse(response => response.url().endsWith(`/api/modules/${firstId}/enabled`) &&
      response.request().method() === 'PATCH');
    await toggle.uncheck();
    assert.equal((await toggled).status(), 200);
    await first.locator('input[name="enabled"]:not([disabled])').waitFor();
    const toggledRow = (await (await context.request.get(base + '/api/modules', {headers})).json())
      .find(row => row.id === firstRow.id);
    assert.equal(toggledRow.enabled, false);
    assert.equal(toggledRow.settings.fixture_marker, 'other tab');
    const duplicate = page.waitForResponse(response => response.url().endsWith('/api/modules') &&
      response.request().method() === 'POST');
    await first.getByRole('button',{name:'Duplicate',exact:true}).click();
    const copy = await (await duplicate).json();
    assert.equal(copy.enabled, false);
    await page.locator(`.module-card.disabled[data-id="${copy.id}"]`).waitFor();
    assert.equal((await context.request.delete(`${base}/api/modules/${copy.id}`, {headers})).status(), 200);
    const reenabled = page.waitForResponse(response => response.url().endsWith(`/api/modules/${firstId}/enabled`) &&
      response.request().method() === 'PATCH');
    await toggle.check();
    assert.equal((await reenabled).status(), 200);
    await page.locator('#addModule input[name="name"]').fill(clockName);
    await page.locator('#addModule select[name="kind"]').selectOption('textbox');
    await page.locator('#addModule button').click();
    await page.getByRole('heading',{name:clockName,exact:true}).waitFor();
    await page.getByRole('button',{name:clockName + ' up',exact:true}).click();
    await page.locator('.module-card').filter({hasText:clockName}).waitFor();
    await page.evaluate(() => window.scrollTo(0,document.body.scrollHeight));
    assert.ok(Math.abs(await page.locator('.live-header').evaluate(el => el.getBoundingClientRect().top)) < 1);
    await page.setViewportSize({width:390,height:844});
    await page.goto(base + '/studio');
    await page.locator('.asset-card').first().waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),'Mobile page overflow');
    await page.getByRole('button',{name:'Adjust LED brightness'}).click();
    await page.locator('#brightnessNumber:not([disabled])').waitFor();
    const rangePosition = require('../app/static/brightness.js').toPosition(1);
    await page.locator('#brightnessRange').evaluate((node,position)=>{node.value=position;node.dispatchEvent(new Event('input'));node.dispatchEvent(new Event('change'));},rangePosition);
    await page.locator('#brightnessState').filter({hasText:/^Saved\.$/}).waitFor();
    assert.equal(await page.locator('#brightnessNumber').inputValue(),'1');
    assert.equal((await (await context.request.get(base+'/api/display/brightness',{headers})).json()).brightness,1);
    await screenshot('brightness-mobile');
    await page.getByRole('button',{name:'Close brightness'}).click();
    await screenshot('studio-mobile');
    // A valid GIF89a: exercises the actual upload form and client-side preview.
    const gif = Buffer.from('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7','base64');
    await page.locator('#importAsset input[type=file]').setInputFiles({name:'tiny.gif',mimeType:'image/gif',buffer:gif});
    await page.locator('#importAsset input[name=name]').fill('UI GIF ' + suffix);
    await page.locator('#importAsset button').click();
    await page.locator('#importPreview').waitFor({state:'visible'});
    await page.locator('#spriteCanvas').scrollIntoViewIfNeeded();
    const bounds = await page.locator('#spriteCanvas').boundingBox();
    await page.mouse.click(bounds.x+15,bounds.y+15);
    await page.locator('#cloneFrame').click();
    assert.equal(await page.locator('.frame-thumb').count(),2);
    await page.locator('#spriteName').fill(spriteName);
    await page.locator('#saveSprite').click();
    await page.getByRole('heading',{name:spriteName,exact:true}).waitFor();
    const card = page.locator('.asset-card').filter({has:page.getByRole('heading',{name:spriteName,exact:true})});
    await card.getByRole('button',{name:'+ Playlist',exact:true}).click();
    await page.locator('.retro-toast').filter({hasText:'Added to playlist'}).waitFor();
    const demo = page.locator('.asset-card').filter({has:page.getByRole('heading',{name:'Starship Patrol',exact:true})});
    await demo.getByRole('button',{name:'▶ Now',exact:true}).click();
    await page.locator('.retro-toast').filter({hasText:'Play once.'}).waitFor();
    const rows = await (await context.request.get(base + '/api/modules',{headers})).json();
    assert.equal(rows.find(row => row.name === 'Starship Patrol').enabled,false);
    assert.equal(rows.find(row => row.key === 'btc').settings.priority_every,30);
    assert.equal(rows.filter(row=>row.key.split('-')[0]==='clock').length,0);
    await page.goto(base + '/time-stage');
    await page.locator('#timeStageFields:not([disabled])').waitFor();
    assert.equal(await page.locator('[data-scene-key]').count(),30);
    assert.equal(await page.locator('#previewScene option').count(),50);
    // A long scene key can arrive at any point in the running clock rotation.
    const statusText=await page.locator('#timeStageStatus strong').first().textContent();
    await page.locator('#timeStageStatus strong').first().evaluate(node=>node.textContent='world_clockwork_factory');
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Time-Stage mobile overflow');
    await page.locator('#timeStageStatus strong').first().evaluate((node,text)=>node.textContent=text,statusText);
    await page.locator('#after_entries').fill('3');
    await page.locator('#interval_seconds').fill('55');
    await page.locator('#selection').selectOption('random');
    await page.locator('[data-tab-target="night"]').click();
    await page.locator('#sleep_enabled').uncheck();
    await page.locator('[data-tab-target="clocks"]').click();
    await page.locator('#profileName').fill('UI evening profile');
    await page.locator('#saveProfile').click();
    await page.locator('#saveTimeStage').click();
    await page.locator('#dirtyState').filter({hasText:'Saved and verified.'}).waitFor();
    let stage=await(await context.request.get(base+'/api/time-stage',{headers})).json();
    assert.equal(stage.config.after_entries,3);assert.equal(stage.config.interval_seconds,55);
    assert.ok(stage.config.profiles['UI evening profile']);
    assert.equal(stage.config.location.source,'weather');
    await page.locator('[data-tab-target="events"]').click();
    await page.locator('[data-category="midnight"] summary').click();
    assert.equal(await page.locator('[data-category="midnight"] [data-event="scene"]').count(),10);
    await page.locator('[data-tab-target="clocks"]').click();
    await page.locator('#previewScene').selectOption('moonrise');
    await page.locator('#previewSnapshot').click();
    await page.locator('#previewFeedback').filter({hasText:'Browser preview'}).waitFor();
    await page.locator('[data-tab-target="sky"]').click();
    const downloadPromise=page.waitForEvent('download');await page.locator('#exportTimeStage').click();
    const download=await downloadPromise, exported=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
    assert.equal(exported.config.sleep.mode,'auto');assert.ok(exported.config.profiles['UI evening profile']);
    const sleepResponse=page.waitForResponse(response=>response.url().endsWith('/api/time-stage/sleep')&&response.request().method()==='POST'&&response.request().postDataJSON()?.mode==='sleep');
    await page.locator('[data-tab-target="night"]').click();
    await page.locator('#sleepNow').click();assert.equal((await sleepResponse).status(),200);
    await page.locator('#timeStageFeedback').filter({hasText:'Sleep controls updated.'}).waitFor();
    stage=await(await context.request.get(base+'/api/time-stage',{headers})).json();assert.equal(stage.status.sleep.active,true);
    assert.equal((await context.request.post(base+'/api/time-stage/preview',{headers,data:{key:'retro_cartridge',physical:true}})).status(),409);
    assert.equal((await context.request.post(base+'/api/display/text',{headers,data:{text:'Not queued'}})).status(),409);
    assert.equal((await context.request.post(base+'/api/debug/pattern',{headers,data:{pattern:'stripes'}})).status(),409);
    const wakeResponse=page.waitForResponse(response=>response.url().endsWith('/api/time-stage/sleep')&&response.request().method()==='POST'&&response.request().postDataJSON()?.mode==='wake');
    await page.locator('#wakeNow').click();assert.equal((await wakeResponse).status(),200);
    await page.locator('#timeStageFeedback').filter({hasText:'Sleep controls updated.'}).waitFor();
    stage=await(await context.request.get(base+'/api/time-stage',{headers})).json();assert.equal(stage.status.sleep.active,false);
    await page.locator('[data-tab-target="clocks"]').click();
    for(const key of ['world_orbital_station','world_greenhouse','world_neon_subway','world_lighthouse','world_clockwork_factory']) {
      await page.locator('#previewScene').selectOption(key);
      const browserResponse=page.waitForResponse(response=>response.url().endsWith('/api/time-stage/preview')&&response.request().postDataJSON()?.key===key&&!response.request().postDataJSON()?.physical);
      await page.locator('#previewSnapshot').click();
      const preview=await browserResponse;assert.equal(preview.status(),200);assert.equal((await preview.json()).pixels.length,256);
      const ledResponse=page.waitForResponse(response=>response.url().endsWith('/api/time-stage/preview')&&response.request().postDataJSON()?.key===key&&response.request().postDataJSON()?.physical);
      await page.locator(`[data-scene-key="${key}"] [data-preview-key]`).click();assert.equal((await ledResponse).status(),200);
    }
    assert.deepEqual((await(await context.request.get(base+'/api/time-stage',{headers})).json()).config,stage.config,'New previews must not save preferences');
    const autoResponse=page.waitForResponse(response=>response.url().endsWith('/api/time-stage/sleep')&&response.request().method()==='POST'&&response.request().postDataJSON()?.mode==='auto');
    await page.locator('[data-tab-target="night"]').click();
    await page.locator('#sleepAuto').click();assert.equal((await autoResponse).status(),200);
    await page.locator('#timeStageFeedback').filter({hasText:'Sleep controls updated.'}).waitFor();
    await screenshot('time-stage-mobile');
    for (const route of ['/advanced','/debug','/mapping','/tools']) {
      await page.goto(base + route); await page.locator('.live-header').waitFor();
    }
    await page.goto(base + '/advanced');
    await page.locator('#connectEnabled:not([disabled])').waitFor();
    assert.match(await page.locator('#connectAddress').textContent(), /https:\/\/127\.0\.0\.1:/);
    assert.ok(!await page.locator('#connectEnabled').isChecked());
    await page.locator('#connectEnabled').check();
    await page.locator('#connectStatus').filter({hasText:'Saved.'}).waitFor();
    await page.locator('#connectBlackout').uncheck();
    await page.locator('#connectStatus').filter({hasText:'Saved.'}).waitFor();
    await page.reload();
    await page.locator('#connectEnabled:not([disabled])').waitFor();
    assert.ok(await page.locator('#connectEnabled').isChecked());
    assert.ok(!await page.locator('#connectBlackout').isChecked());
    await page.locator('#integrations summary').click();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Connect mobile overflow');
    await screenshot('connect-mobile');
    page.once('dialog', dialog => dialog.accept());
    await page.locator('#connectEnabled').uncheck();
    await page.locator('#connectStatus').filter({hasText:'Saved.'}).waitFor();
    assert.deepEqual(errors,[]);

    // Use a real browser session here; the earlier context seeds its token on every navigation.
    const passwordContext = await browser.newContext({viewport:{width:390,height:844}});
    const accountPage = await passwordContext.newPage();
    const initialPassword = 'local-ui-test-only', newPassword = 'new-local-ui-test-only';
    await accountPage.goto(base + '/login');
    await accountPage.locator('#password').fill(initialPassword);
    await accountPage.getByRole('button', {name:'Log in', exact:true}).click();
    await accountPage.waitForURL(base + '/');
    await accountPage.goto(base + '/advanced');
    await accountPage.getByRole('heading', {name:'Web password'}).waitFor();
    await accountPage.getByLabel('Current password', {exact:true}).fill('incorrect');
    await accountPage.getByLabel('New password', {exact:true}).fill(newPassword);
    await accountPage.getByLabel('Repeat new password', {exact:true}).fill(newPassword + '?');
    const changeButton = accountPage.getByRole('button', {name:'Change password'});
    await changeButton.click();
    await accountPage.locator('#passwordStatus').filter({hasText:'The new passwords do not match.'}).waitFor();
    await accountPage.getByLabel('Repeat new password', {exact:true}).fill(newPassword);
    await changeButton.click();
    await accountPage.locator('#passwordStatus').filter({hasText:'The current password is incorrect.'}).waitFor();
    await accountPage.getByLabel('Current password', {exact:true}).fill(initialPassword);
    await changeButton.click();
    await accountPage.locator('#loginStatus').filter({hasText:'Password changed. Log in with your new password.'}).waitFor();
    assert.equal(await accountPage.evaluate(() => localStorage.getItem('token')), null);
    assert.equal((await context.request.get(base + '/api/modules', {headers})).status(), 401);
    await accountPage.locator('#password').fill(newPassword);
    await accountPage.getByRole('button', {name:'Log in', exact:true}).click();
    await accountPage.waitForURL(base + '/');
    const updatedToken = await accountPage.evaluate(() => localStorage.getItem('token'));
    const reset = await passwordContext.request.post(base + '/api/auth/password', {
      headers:{Authorization:`Bearer ${updatedToken}`},
      data:{current_password:newPassword, new_password:initialPassword},
    });
    assert.equal(reset.status(),200);
    await passwordContext.close();
    console.log('UI smoke passed: Time-Stage settings/profiles, 50 previews, midnight choices, sleep/wake safety, export, login/password change, brightness, mobile, playlist, GIF/editor and diagnostics.');
  } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
