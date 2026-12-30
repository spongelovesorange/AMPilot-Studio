// Integration smoke check for the MCP surface: that it exposes NO mutation tool, that an
// unvalidated model is not reported production-ready, and that the research prompt is there.
//
// Deliberately NOT part of `npm test`: it drives tools/ampilot-mcp.mjs against a RUNNING,
// authenticated AMPilot instance, so without one it stops at "AMPilot request failed (401)".
// CI has no such instance. Run it against your own:
//
//     npm run smoke:mcp
//
// It was named .mjs rather than .test.mjs, so the `tests/frontend/*.test.mjs` glob never
// matched it and nothing else referenced it -- it had never run at all.
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';
const client = new Client({ name: 'ampilot-qa', version: '1.0' });
const transport = new StdioClientTransport({ command: process.execPath, args: ['tools/ampilot-mcp.mjs'], env: { ...process.env } });
try {
  await client.connect(transport);
  const { tools } = await client.listTools();
  if (tools.some(t => ['prepare_candidates', 'save_document', 'propose_decision'].includes(t.name))) throw new Error('Unexpected mutation tool exposed');
  const result = await client.callTool({ name: 'inspect_models', arguments: {} });
  if (result.isError) throw new Error('Model inspection failed');
  const parsed = JSON.parse(result.content[0].text);
  if (parsed.production_ready !== false) throw new Error('Unvalidated models were incorrectly marked ready');
  const { prompts } = await client.listPrompts();
  if (!prompts.some(p => p.name === 'evidence-review')) throw new Error('Research prompt missing');
  console.log(JSON.stringify({ tools: tools.length, prompts: prompts.length, model_gate: 'requires_validation', status: 'passed' }));
} finally { await client.close(); }
