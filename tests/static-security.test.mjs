import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { staticSecurityHead } from '../scripts/static-security.mjs';
test('strict executable script policy, hash-pinned inline scripts, no inline handlers', () => {
  const script = 'window.render = true;';
  const hash = createHash('sha256').update(script).digest('base64');
  const output = staticSecurityHead('<html><head><meta charset="utf-8"><script>'+script+'</script><script type="application/ld+json">{"name":"demo"}</script></head></html>');
  const policy = output.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/)[1];
  assert.ok(policy.includes("'sha256-"+hash+"'"));
  assert.match(policy, /script-src-attr 'none'/);
  assert.doesNotMatch(policy.match(/script-src [^;]*/)[0], /unsafe-inline|unsafe-eval/);
  assert.match(policy, /connect-src 'self' https:\/\/alt-cam-crm-api\.onrender\.com/);
  assert.match(policy, /object-src 'none'/);
  assert.match(policy, /frame-src https:\/\/challenges\.cloudflare\.com/);
  assert.match(output, /name="referrer" content="strict-origin-when-cross-origin"/);
  assert.equal(staticSecurityHead(output).match(/http-equiv="Content-Security-Policy"/g).length,1);
});
