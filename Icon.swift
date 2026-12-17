import AppKit

func drawIcon(_ size: Int) -> Data {
    let bitmap = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:size,pixelsHigh:size,bitsPerSample:8,
                                  samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,
                                  bytesPerRow:0,bitsPerPixel:0)!
    let ctx = NSGraphicsContext(bitmapImageRep: bitmap)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current=ctx
    ctx.cgContext.scaleBy(x:CGFloat(size)/1024,y:CGFloat(size)/1024)
    let tile = NSBezierPath(roundedRect:NSRect(x:95,y:95,width:834,height:834), xRadius:197,yRadius:197)
    let violet = NSColor(srgbRed:.init(0.33),green:0.23,blue:0.81,alpha:1)
    NSGraphicsContext.saveGraphicsState()
    let shadow=NSShadow()
    shadow.shadowOffset=NSSize(width:0,height:-10)
    shadow.shadowColor=NSColor.black.withAlphaComponent(0.22)
    shadow.shadowBlurRadius=24
    shadow.set()
    violet.setFill()
    tile.fill()
    NSGraphicsContext.restoreGraphicsState()
    let light = NSColor(srgbRed:0.54,green:0.46,blue:1,alpha:1)
    NSGradient(starting:light,ending:violet)!.draw(in:tile,angle:-75)
    NSColor.white.setStroke()
    let disc=NSBezierPath(ovalIn:NSRect(x:269,y:209,width:486,height:486))
    let loop=NSBezierPath(ovalIn:NSRect(x:447,y:686,width:130,height:130))
    loop.lineWidth=44
    disc.lineWidth=46
    loop.stroke()
    NSGraphicsContext.saveGraphicsState()
    disc.addClip()
    for i in [-1,0,1] {
        let path=NSBezierPath()
        let y=CGFloat(i)*126
        path.move(to:.init(x:215,y:272+y))
        path.curve(to:.init(x:479,y:427+y),controlPoint1:.init(x:330,y:400+y),controlPoint2:.init(x:375,y:390+y))
        path.curve(to:.init(x:816,y:602+y),controlPoint1:.init(x:610,y:470+y),controlPoint2:.init(x:602,y:606+y))
        path.lineWidth=43
        path.stroke()
    }
    NSGraphicsContext.restoreGraphicsState()
    disc.stroke()
    NSGraphicsContext.restoreGraphicsState()
    return bitmap.representation(using:.png,properties:[:])!
}
let directory=URL(fileURLWithPath:"build/Icon.iconset")
for n in [16,32,128,256,512] {
    for multiplier in [1,2] {
        let suffix=multiplier==2 ? "@2x" : ""
        let url=directory.appendingPathComponent("icon_\(n)x\(n)\(suffix).png")
        try drawIcon(n*multiplier).write(to:url)
    }
}
