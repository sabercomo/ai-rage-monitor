import AppKit

enum BeanIcon {
    static func image(score: Int?) -> NSImage {
        let value = score ?? 0
        let fill: NSColor
        if value >= 72 {
            fill = NSColor(calibratedRed: 0.95, green: 0.20, blue: 0.16, alpha: 1)
        } else if value >= 48 {
            fill = NSColor(calibratedRed: 1.0, green: 0.52, blue: 0.16, alpha: 1)
        } else {
            fill = NSColor(calibratedRed: 1.0, green: 0.82, blue: 0.18, alpha: 1)
        }

        let size = NSSize(width: 18, height: 18)
        let image = NSImage(size: size)
        image.lockFocus()
        defer { image.unlockFocus() }

        let bean = NSRect(x: 1.5, y: 1.5, width: 15, height: 15)
        let path = NSBezierPath(ovalIn: bean)
        fill.setFill()
        path.fill()
        NSColor.black.setStroke()
        path.lineWidth = 1.4
        path.stroke()

        NSColor.black.setFill()
        for dx in [5.0, 10.5] {
            NSBezierPath(ovalIn: NSRect(x: dx, y: 8.0, width: 2.2, height: 2.2)).fill()
        }
        let brow = NSBezierPath()
        brow.move(to: NSPoint(x: 4.4, y: 12.4))
        brow.line(to: NSPoint(x: 7.4, y: 11.1))
        brow.move(to: NSPoint(x: 13.6, y: 12.4))
        brow.line(to: NSPoint(x: 10.6, y: 11.1))
        brow.lineWidth = 1.3
        brow.stroke()

        let mouth = NSBezierPath()
        mouth.move(to: NSPoint(x: 6.2, y: 5.2))
        mouth.line(to: NSPoint(x: 11.8, y: 5.2))
        mouth.lineWidth = 1.2
        mouth.stroke()
        return image
    }
}
