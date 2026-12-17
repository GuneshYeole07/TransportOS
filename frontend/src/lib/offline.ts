// Minimal IndexedDB queue for POD submissions captured without connectivity.
// Each entry carries a client_ref so a replayed upload is idempotent on the server.
const DB = "tos-offline", STORE = "pod-queue";

function open(): Promise<IDBDatabase> {
  return new Promise((res, rej) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE, { keyPath: "client_ref" });
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}

export type QueuedPod = { client_ref: string; trip_id: string; trip_no: string; fields: Record<string, string>; photos: Blob[]; signature?: Blob; queued_at: string };

export async function enqueue(item: QueuedPod) {
  const db = await open();
  await new Promise<void>((res, rej) => { const tx = db.transaction(STORE, "readwrite"); tx.objectStore(STORE).put(item); tx.oncomplete = () => res(); tx.onerror = () => rej(tx.error); });
}
export async function list(): Promise<QueuedPod[]> {
  const db = await open();
  return new Promise((res, rej) => { const r = db.transaction(STORE).objectStore(STORE).getAll(); r.onsuccess = () => res(r.result as QueuedPod[]); r.onerror = () => rej(r.error); });
}
export async function remove(ref: string) {
  const db = await open();
  await new Promise<void>((res) => { const tx = db.transaction(STORE, "readwrite"); tx.objectStore(STORE).delete(ref); tx.oncomplete = () => res(); });
}
export function toForm(item: QueuedPod, offline: boolean): FormData {
  const fd = new FormData();
  Object.entries(item.fields).forEach(([k, v]) => v !== "" && v !== undefined && fd.append(k, v));
  fd.append("client_ref", item.client_ref);
  fd.append("offline", offline ? "true" : "false");
  item.photos.forEach((p, i) => fd.append("photos", p, `pod-${i + 1}.jpg`));
  if (item.signature) fd.append("signature", item.signature, "signature.png");
  return fd;
}
