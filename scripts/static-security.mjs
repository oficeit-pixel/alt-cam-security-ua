import fs from 'node:fs/promises';
import path from 'node:path';
import { createHash } from 'node:crypto';

// GitHub Pages cannot configure HTTP response headers. This meta policy is
// enforced in browsers for HTML only; its HTTP-only directives are documented
// separately for a future reverse proxy. Inline executable scripts are pinned,
// not allowed globally. Dynamic style attributes/widgets currently need inline CSS.
export function staticSecurityHead(html) {
  const inline = [];
  for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi)) {
    const attrs = match[1];
    if (/\bsrc\s*=/i.test(attrs) || /\btype\s*=\s*["']application\/ld\+json["']/i.test(attrs)) continue;
    // HTML parsers normalize CR/LF inside script elements.
    const body = match[2].replace(/\r\n?/g, '\n');
    inline.push("'sha256-" + createHash('sha256').update(body).digest('base64') + "'");
  }
  const policy = [
    "default-src 'self'",
    "script-src 'self' https://www.googletagmanager.com https://challenges.cloudflare.com " + [...new Set(inline)].join(' '),
    "script-src-attr 'none'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    // Supplier image URLs change on catalog synchronization. Never permit remote scripts by this rule.
    "img-src 'self' https: data: blob:",
    "connect-src 'self' https://alt-cam-crm-api.onrender.com https://www.googletagmanager.com https://*.google-analytics.com https://*.analytics.google.com",
    "media-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "frame-src https://challenges.cloudflare.com",
    "form-action 'self' https://alt-cam-crm-api.onrender.com"
  ].map(d=>d.trim()).join('; ');
  html = html.replace(/<meta\b[^>]*http-equiv=["']Content-Security-Policy["'][^>]*>/gi, '')
             .replace(/<meta\b[^>]*name=["']referrer["'][^>]*>/gi,'');
  return html.replace(/(<head\b[^>]*>\s*(?:<meta\s+charset=["'][^"']+["']\s*\/?>)?)/i,
    '$1\n<meta http-equiv="Content-Security-Policy" content="'+policy+'">\n<meta name="referrer" content="strict-origin-when-cross-origin">');
}

export async function finalizeStaticSecurity(directory) {
  for (const entry of await fs.readdir(directory, {withFileTypes:true})) {
    const file = path.join(directory, entry.name);
    if (entry.isDirectory()) {
      if (entry.name !== 'assets') await finalizeStaticSecurity(file);
    } else if (entry.name.endsWith('.html')) {
      const html = await fs.readFile(file,'utf8');
      const secured = staticSecurityHead(html);
      if (secured !== html) await fs.writeFile(file, secured);
    }
  }
}
