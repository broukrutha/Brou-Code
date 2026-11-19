// The pinned WebLLM build runs inference inside this worker on the user's GPU.
const checkpoint = 'Qwen2.5-Coder-1.5B-Instruct-q4f32_1-MLC';
let engine;
self.onmessage = async ({data}) => {
  try {
    if (!self.navigator.gpu || !await navigator.gpu.requestAdapter()) {
      throw Error('WebGPU is unavailable. Use the desktop launcher with Ollama, or open this studio in a WebGPU-capable browser.');
    }
    if (!engine) {
      const {CreateMLCEngine} = await import('https://cdn.jsdelivr.net/npm/@mlc-ai/web-llm@0.2.79/lib/index.js');
      engine = await CreateMLCEngine(checkpoint, {initProgressCallback: p=>postMessage({progress:p.text})}, {context_window_size:4096});
    }
    const output=await engine.chat.completions.create({messages:data.messages,temperature:0.15,max_tokens:768,stream:true});
    for await(const part of output) {
      const token=part.choices[0]?.delta?.content;
      if(token)postMessage({token});
    }
    postMessage({done:true});
  } catch(e) {postMessage({error:e.message||String(e)})}
};
