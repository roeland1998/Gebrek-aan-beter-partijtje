ObjC.import("Cocoa");
ObjC.import("CoreImage");

function run(args) {
    if (args.length !== 1) throw new Error("Een deelnemerslink is vereist.");
    const filter = $.CIFilter.filterWithName("CIQRCodeGenerator");
    const message = $.NSString.stringWithString(args[0]).dataUsingEncoding($.NSUTF8StringEncoding);
    filter.setValueForKey(message, "inputMessage");
    const image = filter.outputImage;
    if (!image) throw new Error("QR-code kon niet worden gemaakt.");
    const colors = $.CIFilter.filterWithName("CIFalseColor");
    colors.setValueForKey(image, "inputImage");
    colors.setValueForKey($.CIColor.colorWithRedGreenBlue(220 / 255, 20 / 255, 60 / 255), "inputColor0");
    colors.setValueForKey($.CIColor.colorWithRedGreenBlue(1, 235 / 255, 205 / 255), "inputColor1");
    const coloredImage = colors.outputImage;
    if (!coloredImage) throw new Error("QR-code kon niet worden ingekleurd.");
    const bitmap = $.NSBitmapImageRep.alloc.initWithCIImage(coloredImage);
    const png = bitmap.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $.NSDictionary.dictionary);
    if (!png) throw new Error("QR-code kon niet worden opgeslagen.");
    return ObjC.unwrap(png.base64EncodedStringWithOptions(0));
}
