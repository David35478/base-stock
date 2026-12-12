"use client";

import { useState } from "react";

export function CopyValue({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      const area = document.createElement("textarea");
      area.value = value;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(area);
      setCopied(ok);
    }
    window.setTimeout(() => setCopied(false), 1600);
  }

  return (
    <span className="copy-field">
      <span className="panel-val">{value}</span>
      <button type="button" className="copy-btn" onClick={copy} aria-label={`Copy ${value}`}>
        {copied ? "Copied" : "Copy"}
      </button>
    </span>
  );
}
