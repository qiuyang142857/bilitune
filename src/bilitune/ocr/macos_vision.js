// macOS 文字识别：通过 JXA 调用系统 Vision 框架（无需安装任何东西）。
// 用法：osascript -l JavaScript macos_vision.js <图片路径>
// 输出 JSON：[{text, x, y, w, h}]，坐标为 0–1，原点在左上角。
ObjC.import("Foundation");
ObjC.import("Vision");

function run(argv) {
  const url = $.NSURL.fileURLWithPath(argv[0]);
  const handler = $.VNImageRequestHandler.alloc.initWithURLOptions(url, $({}));
  const req = $.VNRecognizeTextRequest.alloc.init;
  req.recognitionLevel = 0;                 // VNRequestTextRecognitionLevelAccurate
  req.usesLanguageCorrection = true;
  req.recognitionLanguages = $(["zh-Hans", "zh-Hant", "en-US"]);
  const err = Ref();
  const ok = handler.performRequestsError($([req]), err);
  if (!ok) {
    return JSON.stringify({ error: "识别失败：" + (err[0] ? ObjC.unwrap(err[0].localizedDescription) : "未知错误") });
  }
  const results = req.results;
  const out = [];
  for (let i = 0; i < results.count; i++) {
    const obs = results.objectAtIndex(i);
    const cands = obs.topCandidates(1);
    if (cands.count === 0) continue;
    const bb = obs.boundingBox;  // 左下角为原点
    out.push({
      text: ObjC.unwrap(cands.objectAtIndex(0).string),
      x: bb.origin.x, y: 1 - bb.origin.y - bb.size.height, w: bb.size.width, h: bb.size.height,
    });
  }
  return JSON.stringify(out);
}
