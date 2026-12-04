const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source=fs.readFileSync('editor/local_ui/app.js','utf8');
const functions=source.slice(source.indexOf('const pageTrail = []'),source.indexOf('\nfunction newVideo('));
const context=vm.createContext({screen:'home',resultId:null,creation:null,project:null,uploadBusy:false,audition:null,profileOnboarding:false,returnToCreation:false,
 requestTimeline(){},pauseSources(){},toast(){},rememberProfileOnboarding(){},window:{scrollTo(){}},playing:false});
vm.runInContext(functions+'\nfunction render(){activePage=pageLocation();} render();',context);
function run(code){return vm.runInContext(code,context)}
run('go("settings");goBack()');assert.equal(context.screen,'home');assert.equal(run('pageTrail.length'),0);
run('creation={inputs:{topic:"Retain this"}};go("content-details");go("content-formats");go("settings");goBack()');
assert.equal(context.screen,'content-formats');assert.equal(context.creation.inputs.topic,'Retain this');
run('goBack()');assert.equal(context.screen,'content-details');
run('go("home");resultId="video-one";go("content-result");go("content-queue");resultId="video-two";go("content-result");goBack()');
assert.equal(context.screen,'content-queue');run('goBack()');assert.equal(context.resultId,'video-one');assert.equal(context.screen,'content-result');
run('go("brand-profile");uploadBusy=true;goBack()');assert.equal(context.screen,'brand-profile');run('uploadBusy=false;goBack()');assert.equal(context.screen,'content-result');
run('go("home");goBack()');assert.equal(context.screen,'home');assert.equal(run('pageTrail.length'),0);
console.log('Navigation: prior pages, wizard drafts, result context, upload guard and home passed.');
