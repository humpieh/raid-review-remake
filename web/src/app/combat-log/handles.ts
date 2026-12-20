/**
 * Remembers the WoW Logs folder between sessions. A FileSystemDirectoryHandle can be stored in IndexedDB;
 * the permission to use it is granted by the browser (in an installed app it stays granted).
 */
const DATABASE = 'raid-review';
const STORE = 'handles';
const WOW_LOGS_DIR = 'wowLogsDir';

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DATABASE, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run<T>(mode: IDBTransactionMode, work: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  try {
    return await new Promise<T>((resolve, reject) => {
      const request = work(db.transaction(STORE, mode).objectStore(STORE));
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  } finally {
    db.close(); // waits for the transaction to finish, so a write still commits
  }
}

export function saveWowLogsDir(handle: FileSystemDirectoryHandle): Promise<IDBValidKey> {
  return run('readwrite', (store) => store.put(handle, WOW_LOGS_DIR));
}

export function loadWowLogsDir(): Promise<FileSystemDirectoryHandle | null> {
  return run('readonly', (store) => store.get(WOW_LOGS_DIR)).then((handle) =>
    handle ? (handle as FileSystemDirectoryHandle) : null,
  );
}
