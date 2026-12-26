import AppKit

// Draw the Berean monogram at each target resolution.
let folder = URL(fileURLWithPath: CommandLine.arguments[1])
for base in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let side = base * scale
        let canvas = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: side, pixelsHigh: side,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
        NSGraphicsContext.saveGraphicsState()
        let context = NSGraphicsContext(bitmapImageRep: canvas)!
        NSGraphicsContext.current = context
        context.cgContext.scaleBy(x: CGFloat(side)/1024, y: CGFloat(side)/1024)
        NSColor(srgbRed: 0.06, green: 0.22, blue: 0.23, alpha: 1).setFill()
        NSBezierPath(roundedRect: NSRect(x: 72, y: 72, width: 880, height: 880), xRadius: 200, yRadius: 200).fill()
        let gold = NSColor(srgbRed: 0.97, green: 0.80, blue: 0.49, alpha: 1)
        let style: [NSAttributedString.Key: Any] = [.font: NSFont(name: "Georgia-Bold", size: 690) ?? NSFont.boldSystemFont(ofSize: 690), .foregroundColor: gold]
        let letter = "B" as NSString
        letter.draw(at: NSPoint(x: (1024 - letter.size(withAttributes: style).width)/2, y: 125), withAttributes: style)
        gold.setFill()
        NSBezierPath(roundedRect: NSRect(x: 280, y: 190, width: 464, height: 28), xRadius: 14, yRadius: 14).fill()
        NSGraphicsContext.restoreGraphicsState()
        let name = "icon_\(base)x\(base)" + (scale == 1 ? "" : "@2x") + ".png"
        try canvas.representation(using: .png, properties: [:])!.write(to: folder.appendingPathComponent(name))
    }
}
