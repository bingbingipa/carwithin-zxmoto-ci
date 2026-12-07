#!/usr/bin/env python3
"""生成 ZXTheme.m：把 theme.css 与 6 个 tabBar 图标以 base64 内嵌进 dylib。

用法: python3 gen.py <theme.css> <tabBar目录> <输出.m>
"""
import base64, os, sys

ICONS = ["servePage", "servePage_click", "userCar", "userCar_click",
         "userPage", "userPage_click"]

HEAD = r'''
// ZXTheme — ZXMOTO 界面美化注入
//   · WKWebView: documentEnd 注入 theme.css
//   · NSData/UIImage/NSBundle: static/img/tabBar/*.png 换成内嵌图标
// 构建: xcrun --sdk iphoneos clang -arch arm64 -dynamiclib -fobjc-arc -fblocks
//        -framework Foundation -framework UIKit -framework WebKit
//        -install_name @executable_path/ZXTheme.dylib -o ZXTheme.dylib ZXTheme.m

#import <Foundation/Foundation.h>
#import <UIKit/UIKit.h>
#import <WebKit/WebKit.h>
#import <objc/runtime.h>

static NSString *const kZXCSSB64 = @"__CSS_B64__";

static NSDictionary<NSString *, NSString *> *kZXIconB64 = @{
__ICONS__
};

static NSString *ZXDecode(NSString *b64) {
    NSData *d = [[NSData alloc] initWithBase64EncodedString:b64 options:0];
    return d ? [[NSString alloc] initWithData:d encoding:NSUTF8StringEncoding] : nil;
}

// ---------- 图标落盘 ----------
static NSMutableDictionary<NSString *, NSString *> *kZXIconPath;

static void ZXPrepareIcons(void) {
    if (kZXIconPath) return;
    kZXIconPath = [NSMutableDictionary dictionary];
    NSString *dir = [NSTemporaryDirectory() stringByAppendingPathComponent:@"zx-theme"];
    [[NSFileManager defaultManager] createDirectoryAtPath:dir
                              withIntermediateDirectories:YES attributes:nil error:NULL];
    for (NSString *name in kZXIconB64) {
        NSData *d = [[NSData alloc] initWithBase64EncodedString:kZXIconB64[name] options:0];
        if (!d) continue;
        NSString *p = [dir stringByAppendingPathComponent:[name stringByAppendingString:@".png"]];
        if (![[NSFileManager defaultManager] fileExistsAtPath:p]) [d writeToFile:p atomically:YES];
        kZXIconPath[name] = p;
    }
}

static NSString *ZXIconForPath(NSString *path) {
    if (![path isKindOfClass:[NSString class]] || ![path hasSuffix:@".png"]) return nil;
    if ([path rangeOfString:@"tabBar/"].location == NSNotFound) return nil;
    ZXPrepareIcons();
    return kZXIconPath[[path.lastPathComponent stringByDeletingPathExtension]];
}

// ---------- 注入脚本 ----------
static NSString *ZXInjectionScript(void) {
    static NSString *script;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSString *css = ZXDecode(kZXCSSB64) ?: @"";
        NSData *jd = [NSJSONSerialization dataWithJSONObject:@[css] options:0 error:NULL];
        NSString *arr = [[NSString alloc] initWithData:jd encoding:NSUTF8StringEncoding];
        NSString *cssJSON = arr.length > 2
            ? [arr substringWithRange:NSMakeRange(1, arr.length - 2)] : @"\"\"";
        script = [NSString stringWithFormat:
            @"(function(){var css=%@;"
             "function a(){var h=document.head||document.documentElement;if(!h)return;"
             "var s=document.getElementById('zx-theme');"
             "if(!s){s=document.createElement('style');s.id='zx-theme';h.appendChild(s);}"
             "if(s.textContent!==css)s.textContent=css;}"
             "a();document.addEventListener('DOMContentLoaded',a);"
             "setTimeout(a,300);setTimeout(a,1500);})();", cssJSON];
    });
    return script;
}

// ---------- hooks ----------
static IMP origInitCfg, origData, origImage, origPathRes;

static id zxInitCfg(id self, SEL _cmd, CGRect frame, WKWebViewConfiguration *cfg) {
    @try {
        WKWebViewConfiguration *c = cfg ?: [[WKWebViewConfiguration alloc] init];
        WKUserScript *s = [[WKUserScript alloc] initWithSource:ZXInjectionScript()
                                                injectionTime:WKUserScriptInjectionTimeAtDocumentEnd
                                             forMainFrameOnly:NO];
        [c.userContentController addUserScript:s];
        return ((id (*)(id, SEL, CGRect, WKWebViewConfiguration *))origInitCfg)(self, _cmd, frame, c);
    } @catch (NSException *e) {
        return ((id (*)(id, SEL, CGRect, WKWebViewConfiguration *))origInitCfg)(self, _cmd, frame, cfg);
    }
}

static id zxData(id self, SEL _cmd, NSString *path) {
    NSString *p = ZXIconForPath(path);
    if (p) {
        id d = ((id (*)(id, SEL, NSString *))origData)(self, _cmd, p);
        if (d) return d;
    }
    return ((id (*)(id, SEL, NSString *))origData)(self, _cmd, path);
}

static id zxImage(id self, SEL _cmd, NSString *path) {
    NSString *p = ZXIconForPath(path);
    if (p) {
        id i = ((id (*)(id, SEL, NSString *))origImage)(self, _cmd, p);
        if (i) return i;
    }
    return ((id (*)(id, SEL, NSString *))origImage)(self, _cmd, path);
}

static NSString *zxPathRes(id self, SEL _cmd, NSString *name, NSString *ext) {
    NSString *r = ((NSString *(*)(id, SEL, NSString *, NSString *))origPathRes)(self, _cmd, name, ext);
    if (r && [ext.lowercaseString isEqualToString:@"png"] &&
        [r rangeOfString:@"tabBar/"].location != NSNotFound) {
        ZXPrepareIcons();
        NSString *p = kZXIconPath[name.lastPathComponent];
        if (p) return p;
    }
    return r;
}

// ---------- 兜底：若页面用新 config 重建了 userContentController，再补一次 ----------
static IMP origDidMove;

static void zxDidMove(id self, SEL _cmd) {
    ((void (*)(id, SEL))origDidMove)(self, _cmd);
    static char kInjected;
    if (objc_getAssociatedObject(self, &kInjected)) return;
    objc_setAssociatedObject(self, &kInjected, @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    __weak id weakSelf = self;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.5 * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{
        id wv = weakSelf;
        if ([wv isKindOfClass:[WKWebView class]]) {
            [(WKWebView *)wv evaluateJavaScript:ZXInjectionScript() completionHandler:nil];
        }
    });
}

static void ZXSwizzle(Class cls, SEL sel, IMP newImp, IMP *store, BOOL isClass) {
    if (!cls) return;
    Method m = isClass ? class_getClassMethod(cls, sel) : class_getInstanceMethod(cls, sel);
    if (!m) return;
    *store = method_getImplementation(m);
    method_setImplementation(m, newImp);
}

__attribute__((constructor))
static void ZXThemeInit(void) {
    ZXPrepareIcons();
    ZXSwizzle(objc_getClass("WKWebView"), @selector(initWithFrame:configuration:),
              (IMP)zxInitCfg, &origInitCfg, NO);
    ZXSwizzle(objc_getClass("NSData"), @selector(dataWithContentsOfFile:),
              (IMP)zxData, &origData, YES);
    ZXSwizzle(objc_getClass("UIImage"), @selector(imageWithContentsOfFile:),
              (IMP)zxImage, &origImage, YES);
    ZXSwizzle(objc_getClass("NSBundle"), @selector(pathForResource:ofType:),
              (IMP)zxPathRes, &origPathRes, NO);
    ZXSwizzle(objc_getClass("WKWebView"), @selector(didMoveToWindow),
              (IMP)zxDidMove, &origDidMove, NO);
    NSLog(@"[ZXTheme] loaded");
}
'''


def b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def main(css_path, icon_dir, out_path):
    css = b64(css_path)
    icons = ",\n".join(
        '    @"%s": @"%s"' % (n, b64(os.path.join(icon_dir, n + ".png"))) for n in ICONS
    )
    src = HEAD.replace("__CSS_B64__", css).replace("__ICONS__", icons)
    with open(out_path, "w") as f:
        f.write(src)
    print("wrote", out_path, len(src), "bytes")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
