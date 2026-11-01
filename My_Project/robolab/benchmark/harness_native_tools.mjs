// Official Harness tools execute in a controller-owned workspace namespace.
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';
import { createInterface } from 'node:readline';

const [workspace, modules, model] = process.argv.slice(2);
const require = createRequire(new URL('../package.json', pathToFileURL(modules + '/')));
const load = async name => import(pathToFileURL(require.resolve('@deepseek-ai/' + name)));
const { Context, Service } = await load('cordis');
const ctx = new Context();
// The executor has no model credentials/network. Only route metadata crosses
// this boundary, so the official image tool can check its declared modality.
class RouteMetadata extends Service {
  constructor(ctx) { super(ctx, 'llm'); }
  async resolveModelInfo(provider, requested) {
    if (provider !== 'controller' || requested !== model) throw new Error('Unknown executor model route');
    return { inputModalities: ['text', 'image'] };
  }
}
await ctx.plugin(RouteMetadata);
for (const [name, config] of [
  ['dsh-system-prompt', {}], ['dsh-tools', { mode: 'native' }],
  ['dsh-fs-local', { cwd: workspace }],
  ['dsh-attachment-local', { dshHome: '/tmp/.harness-native' }],
  ['dsh-tool-fs', {}], ['dsh-shell-env', {}], ['dsh-subprocess-local', {}],
  ['dsh-bash-local', { cwd: workspace, timeoutMs: 120000, maxTimeoutMs: 600000 }],
  ['dsh-jobs-local', {}], ['dsh-tool-jobs', { completionDelivery: 'quiet' }],
  ['dsh-tool-bash', {}], ['dsh-tool-fs-search', { sampleOverCapGlobResults: false }],
]) {
  const plugin = await load(name);
  await ctx.plugin(plugin.default ?? plugin, config);
}
const send = value => process.stdout.write(JSON.stringify(value) + '\n');
const input = createInterface({ input: process.stdin });
let active;
const abort = () => { active?.abort(); input.close(); };
process.on('SIGTERM', abort);
process.on('SIGINT', abort);
const sections = (await ctx.systemPrompt.assemble()).sections.filter(section => section.name.startsWith('tool:'));
send({ ready: true, tools: ctx.tools.schemas(), sections, backend: 'harness-native-v1' });
try {
  for await (const line of input) {
    const request = JSON.parse(line);
    if (request.type === 'jobs') {
      send({ id: request.id, active: ctx.jobs.list().some(job => job.status === 'running') });
      continue;
    }
    if (request.type === 'cancel_jobs') {
      const jobs = ctx.jobs.list().filter(job => job.status === 'running');
      for (const job of jobs) ctx.jobs.kill(job.id, undefined, 'Controller closeout');
      await Promise.all(jobs.map(job => ctx.jobs.wait(job.id, 2000)));
      if (ctx.jobs.list().some(job => job.status === 'running')) throw new Error('Background jobs did not stop');
      send({ id: request.id, ok: true });
      continue;
    }
    active = new AbortController();
    try {
      const result = await ctx.tools.execute({
        callId: request.id, name: request.name, arguments: request.arguments, signal: active.signal,
        ...(request.name === 'read_image' ? { agent: {
          options: { provider: 'controller', model },
          session: { header: { cwd: workspace }, requestHeader: () => ({ config: { provider: 'controller', model } }) },
        } } : {}),
      });
      const content = [];
      for (const block of result.content) {
        if (block.type === 'image') {
          const image = await ctx.attachments.readImage(block.attachment);
          content.push({ type: 'input_image', image_url: `data:${image.ref.mediaType};base64,${Buffer.from(image.data).toString('base64')}` });
        } else if (block.type === 'text') content.push({ type: 'input_text', text: block.text });
        else throw new Error('Unsupported native tool content: ' + block.type);
      }
      send({ id: request.id, result: { ok: !result.isError, content, error: result.error } });
    } catch (error) {
      send({ id: request.id, result: { ok: false, error: String(error), content: [] } });
    } finally { active = undefined; }
  }
} finally { await ctx.fiber.dispose(); }
