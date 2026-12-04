// #61 0.4절: 기준점 모델 1장(640×360) WebGPU 처리 시간. 연속 200장 중앙값(준비 20장 뺌). 입력은 난수(시간만 잰다)
const ORT_DIR = '/analysis/models/onnxruntime-web-1.31.1/';
export async function run(n = 200, model = '/analysis/models/fieldkp61/model.onnx') {
  const ort = await import(ORT_DIR + 'ort.webgpu.bundle.min.mjs');
  ort.env.wasm.wasmPaths = ORT_DIR;
  const t0 = performance.now();
  const session = await ort.InferenceSession.create(model, {executionProviders: ['webgpu']});
  const createMs = performance.now() - t0;
  const data = new Float32Array(3 * 360 * 640).map(() => Math.random());
  const feed = {[session.inputNames[0]]: new ort.Tensor('float32', data, [1, 3, 360, 640])};
  const ms = [];
  for (let k = 0; k < n + 20; k++) {
    const t = performance.now();
    const out = await session.run(feed);
    await out[session.outputNames[0]].getData?.();
    if (k >= 20) ms.push(performance.now() - t);
  }
  ms.sort((a, b) => a - b);
  return {createMs: Math.round(createMs), n: ms.length, medianMs: +ms[ms.length >> 1].toFixed(1), p90Ms: +ms[Math.floor(ms.length * 0.9)].toFixed(1), maxMs: +ms.at(-1).toFixed(1)};
}
