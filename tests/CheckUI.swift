import AppKit
import WebKit
extension App {
    func runTest() {
        let js = """
        window.addEventListener('error', event=>{document.body.dataset.error=event.message + ' ' +event.lineno});
        window.addEventListener('unhandledrejection', event=>{document.body.dataset.error=String(event.reason)});
        window.checkSize=(mm)=>{
          const button=$('#heightPresets [aria-pressed=true]');
          const isPreset=$$('#heightPresets button').some(b=>+b.value===mm);
          if(settings.height!==mm || +$('#height').value!==mm || +$('#n-height').value!==mm ||
             +$('#printHeight').value!==mm || (isPreset ? +button?.value!==mm : !!button) ||
             !$('#dims').textContent.includes(' × '+mm+' × ')) {
            document.body.dataset.error='Incorrect height '+mm;
          }
        };
        window.testStroke=(x,y)=>{
          const box=$('#editSurface').getBoundingClientRect();
          const point={clientX:box.left+x*box.width,clientY:box.top+y*box.height,button:0,pointerId:999};
          const capture=scene.setPointerCapture;
          scene.setPointerCapture=()=>{};
          try{scene.onpointerdown(point);point.clientX+=12;scene.onpointermove(point);scene.onpointerup({...point,type:'pointerup'})}
          finally{scene.setPointerCapture=capture}
        };
        """
        web.configuration.userContentController.addUserScript(WKUserScript(source:js,injectionTime:.atDocumentStart,forMainFrameOnly:true))
        if ProcessInfo.processInfo.environment["SLEPOK_STUDIO"]=="1" {
            let cameras = try! String(contentsOfFile:"tests/calibration.js", encoding:.utf8)
            let model = try! String(contentsOfFile:"build/studio/calibration.json", encoding:.utf8)
            let fixture = cameras + "\nwindow.demoFace = " + model
            web.configuration.userContentController.addUserScript(WKUserScript(source:fixture,injectionTime:.atDocumentStart,forMainFrameOnly:true))
        }
        window.setContentSize(NSSize(width:1280,height:840))
        func capture(_ i: Int, _ attempts: Int = 0) {
            DispatchQueue.main.asyncAfter(deadline:.now()+0.55) { [self] in
                let variants = ProcessInfo.processInfo.environment["SLEPOK_VARIANTS"]=="1"
                let expr="JSON.stringify([document.body.dataset.error,document.getElementById('toast').textContent,typeof working!=='undefined'&&!working&&!document.querySelector('#variantDialog[aria-busy=true]'),document.getElementById('dims').textContent,settings.style,Number(autoCrop),Number(hasMesh),settings.face_detail,settings.smoothing,settings.rim, settings.rim_width,mode, strokes.length,simulation?.layers,document.querySelector('aside').scrollHeight-document.querySelector('aside').clientHeight,usedViews,$('#viewFeedback').textContent,$('#variantStatus').textContent,$('#batchText').textContent,$('#variantCount').textContent, settings.shape, document.documentElement.scrollWidth-innerWidth, $$('.variantCard:not([hidden]) :is(strong,small)').filter(el=>el.scrollWidth>el.clientWidth).map(el=>el.textContent)])"
                web.evaluateJavaScript(expr) { [self] value, error in
                    let state = value as? String ?? String(describing:error)
                    if !state.contains(",true,") && attempts<140 {
                        capture(i,attempts+1)
                        return
                    }
                    print(state)
                    let config = WKSnapshotConfiguration()
                    config.snapshotWidth = 640
                    self.web.takeSnapshot(with:config) { [self] img,err in
                        if let raw = img?.tiffRepresentation,let rep = NSBitmapImageRep(data:raw),let png=rep.representation(using:.png,properties:[:]){
                            try? png.write(to:URL(fileURLWithPath:"/tmp/slepok-tests/ui-\(i).png"))
                        }
                        let labelSteps = [
                            "$('#customize').click()",
                            "$('#inscription').value='София'; $('#inscription').dispatchEvent(new Event('input')); $('#year').value='2026'; $('#year').dispatchEvent(new Event('input')); $('[data-symbol=star]').click()",
                            "$('[data-shape=heart]').click(); $('[data-symbol=heart]').click()",
                            "$('[data-lettering=engraved]').click(); $('#typeface').value='italic'; $('#typeface').dispatchEvent(new Event('change'))",
                            "$('[data-tab=vector]').click()",
                            "$('#style').value='height';$('#style').dispatchEvent(new Event('change'))",
                            "$('[data-tab=model]').click(); $('[data-shape=tree]').click(); $('#placement').value='straight';$('#placement').dispatchEvent(new Event('change'));$('[data-symbol=snow]').click()",
                            "$('#backing').click(); $('[data-shape=flake]').click()",
                            "$('[data-shape=oval]').click(); $('#placement').value='top';$('#placement').dispatchEvent(new Event('change')); $('[data-symbol=bow]').click(); $('#symbol_place').value='opposite';$('#symbol_place').dispatchEvent(new Event('change'))",
                            "$('[data-tab=edit]').click()",
                            "$('[data-tab=print]').click()",
                            "$('[data-tab=model]').click();$('[data-shape=silhouette]').click()",
                            "$('#resetLabel').click()",
                            "$('#finishLabel').click(); $('[data-section=rim]').click(); $('[data-rim=braid]').click()"
                        ]
                        let variantSteps = [
                            "Object.assign(settings,{height:100,inscription:'София',year:'2026',symbol:'star',backing:false,rim:'braid'});showState();run();void 0",
                            "$('#variants').click()",
                            "$$('.variantCheck input')[1].click();$$('.variantCheck input')[3].click()",
                            "$('#variantFormat').value='all';$('#saveVariants').click()",
                            "$('[data-set=rims]').click();$('#allVariants').click()",
                            "$('[data-set=styles]').click(); $('#variantLight').value=59;$('#variantLight').dispatchEvent(new Event('input'));$('#variantsPlus').click()",
                            "$('#variantsHome').click(); $('[data-set=shapes]').click()",
                            "$('[data-set=mix]').click(); $('#remix').click()",
                            "$$('.variantDesc button')[2].click()",
                            "$('#variants').click();$('[data-set=rims]').click()",
                            "$('#closeVariants').click();$('#variants').click();$('#closeVariants').click()",
                            "$('[data-tab=vector]').click()",
                            "$('#variants').click()",
                            "$('#allVariants').click();$('[data-set=rims]').click();$('#allVariants').click()",
                            "$('[data-set=picked]').click()",
                            "$('#nextPicked').click()",
                            "$('#prevPicked').click()",
                            "$('#clearPicks').click();$$('.variantCheck input')[2].click();$$('.variantCheck input')[6].click();$('[data-set=styles]').click()",
                            "$$('.variantCheck input')[1].click();$('[data-set=picked]').click()",
                            "$('#variantFormat').value='svg';$('#saveVariants').click()",
                            "$('#variantFormat').value='all';$('#saveVariants').click();setTimeout(()=>$('#stopVariants').click(),550);void 0",
                            "$('#closeVariants').click()",
                            "$('#variants').click()",
                            "$('[data-set=styles]').click()",
                            """
                            const panel=$('.variantImage'), capture=panel.setPointerCapture, has=panel.hasPointerCapture;
                            panel.setPointerCapture=()=>{};panel.hasPointerCapture=()=>true;
                            try {
                                for(const shiftKey of [false,true]){
                                    const p={clientX:12,clientY:45,shiftKey,button:0,pointerId:999};
                                    panel.onpointerdown(p);p.clientX+=shiftKey?14:44;p.clientY+=8;
                                    panel.onpointermove(p);panel.onpointerup(p)
                                }
                            } finally {panel.setPointerCapture=capture;panel.hasPointerCapture=has}
                            void 0
                            """,
                            "$('#closeVariants').click()"
                        ]
                        let sizes = ProcessInfo.processInfo.environment["SLEPOK_SIZES"]=="1"
                        let sizeSteps = [
                            "checkSize(120);$('#heightPresets button[value=\"80\"]').click()",
                            "checkSize(80);$('#n-height').value='117';$('#n-height').dispatchEvent(new Event('change'))",
                            "checkSize(117);$('[data-tab=print]').click()",
                            "checkSize(117);$('#printHeight').value=140;$('#printHeight').dispatchEvent(new Event('input'))",
                            "checkSize(140);$('[data-tab=model]').click();$('[data-section=sizes]').click()",
                            "checkSize(140);$('#reset').click()",
                            "checkSize(120);$('#height').value=50;$('#height').dispatchEvent(new Event('input'))",
                            "checkSize(50);$('#n-height').value='200';$('#n-height').dispatchEvent(new Event('change'))",
                            "checkSize(170);$('#heightPresets button[value=\"120\"]').click();$('[data-tab=vector]').click()",
                            "checkSize(120);Object.assign(settings,{inscription:'София',year:'2026',symbol:'star',backing:false,rim:'braid'});$('[data-section=relief]').click();$('[data-tab=model]').click()",
                            "checkSize(120);$('#variants').click()",
                            "checkSize(120);$$('.variantDesc button')[1].click()",
                            "checkSize(120);$('#customize').click()",
                            "checkSize(120);$('#finishLabel').click();$('#heightPresets button[value=\"100\"]').click()",
                            "checkSize(100);$('#heightPresets button[value=\"160\"]').click()",
                            "checkSize(160);$('#heightPresets button[value=\"120\"]').click()",
                            "checkSize(120)"
                        ]
                        if (variants && i==9) || (sizes && i==13) { self.window.setContentSize(NSSize(width:950,height:635)) }
                        let steps = sizes ? sizeSteps : variants ? variantSteps : ProcessInfo.processInfo.environment["SLEPOK_LABELS"]=="1" ? labelSteps : ProcessInfo.processInfo.environment["SLEPOK_STUDIO"]=="1" ? [
                            "$('#angles').click()",
                            "$('#angleDialog').close(); $('[data-tab=edit]').click()",
                            "testStroke(.47,.52)",
                            "$('#undo').click()",
                            "$('#redo').click()",
                            "$('[data-brush=erase]').click()",
                            "testStroke(.21,.23)",
                            "$('[data-brush=restore]').click();testStroke(.21,.23)",
                            "$('[data-tab=model]').click()",
                            "$('[data-tab=print]').click()",
                            "$('#slice').value=28;$('#slice').dispatchEvent(new Event('input'))",
                            "$('#nozzle').value='0.6';$('#nozzle').dispatchEvent(new Event('change'))",
                            "$('[data-tab=vector]').click()",
                            "$('[data-tab=model]').click()",
                            "$('[data-tab=edit]').click()",
                            "$('#clearPaint').click()",
                            "$('#undo').click()",
                            "$('#angles').click();cameraViews(demoFace);void 0",
                            "$('#mix').value=0;$('#mix').dispatchEvent(new Event('input'))",
                            "$('#mix').value=95;$('#mix').dispatchEvent(new Event('input'))",
                            "$('#viewRows button')?.click()",
                            "$('#angleDialog').close();$('[data-tab=model]').click()"
                        ] : [
                            "document.querySelector('[data-tab=vector]').click()",
                            "document.querySelector('[data-shape=silhouette]').click()",
                            "document.querySelector('[data-tab=model]').click()",
                            "document.querySelector('#crop').click()",
                            "document.querySelector('#cropDialog').close(); document.querySelector('#exportSVG').click()",
                            "document.querySelector('#svgDialog').close(); document.querySelector('#backing').click()",
                            "document.querySelector('[data-shape=circle]').click()",
                            "document.querySelector('[data-tab=vector]').click()",
                            "document.querySelector('#backing').click()",
                            "$('[data-tab=model]').click(); $('#reliefStyle').value='cameo'; $('#reliefStyle').dispatchEvent(new Event('change'))",
                            "$('#n-face_detail').value='90'; $('#n-face_detail').dispatchEvent(new Event('change')); $('#smoothing').value=80; $('#smoothing').dispatchEvent(new Event('input'))",
                            "$('[data-section=sizes]').click()",
                            "$('#auto').click()",
                            "$('[data-section=relief]').click(); $('#reliefStyle').value='classic'; $('#reliefStyle').dispatchEvent(new Event('change'))",
                            "$('#auto').click(); $('#reset').click()",
                            "$('#crop').click(); $('#uncrop').click(); $('#apply').click()",
                            "$('#help').click()",
                            "$('#guide').close(); $('#auto').click(); $('[data-section=rim]').click()",
                            "$('[data-rim=braid]').click()",
                            "$('[data-rim=knit]').click()",
                            "$('#rim_width').value=7.5; $('#rim_width').dispatchEvent(new Event('input'))",
                            "$('[data-rim=snow]').click(); $('#backing').click()",
                            "$('[data-tab=vector]').click()",
                            "$('#style').value='height'; $('#style').dispatchEvent(new Event('change'))",
                            "$('[data-tab=model]').click(); $('[data-shape=silhouette]').click(); $('[data-rim=pearls]').click()",
                            "$('[data-rim=laurel]').click(); $('#backing').click()",
                            "$('#reset').click()"
                        ]
                        if i>=steps.count { NSApp.terminate(nil);return }
                        self.web.evaluateJavaScript(steps[i])
                        capture(i+1)
                    }
                }
            }
        }
        capture(0)
    }
}
