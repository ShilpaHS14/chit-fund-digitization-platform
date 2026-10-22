const BASE = import.meta.env.VITE_API || "http://localhost:8000/api";
export const WS = BASE.replace("http", "ws");

export async function api(path, { method = "GET", body, form } = {}) {
  const headers = {};
  const t = localStorage.getItem("token");
  if (t) headers.Authorization = "Bearer " + t;
  let payload;
  if (form) payload = new URLSearchParams(form);
  else if (body) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  const r = await fetch(BASE + path, { method, headers, body: payload });
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new Error(typeof e.detail === "string" ? e.detail : "Please check the values you entered");
  }
  return r.json();
}

export async function download(path, name) {
  const r = await fetch(BASE + path, { headers: { Authorization: "Bearer " + localStorage.getItem("token") } });
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a"); a.href = url; a.download = name; a.click();
}

export const inr = (n) => "₹" + Number(n).toLocaleString("en-IN");