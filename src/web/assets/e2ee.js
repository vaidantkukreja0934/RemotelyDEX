// Browser-side WebCrypto E2EE client & Relay Transport (ECDH P-256 + HKDF-SHA256 + AES-256-GCM)
// Matches src/server/e2ee.py and src/server/relay_client.py.

function b64u(buf) {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let bin = '';
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function unb64u(str) {
  const pad = '='.repeat((4 - (str.length % 4)) % 4);
  const bin = atob(str.replace(/-/g, '+').replace(/_/g, '/') + pad);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function bytesToB64(bytes) {
  let bin = '';
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}

function b64ToBytes(str) {
  const bin = atob(str);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function normalizeFingerprint(fp) {
  const clean = String(fp || '').replace(/[^a-fA-F0-9]/g, '').toUpperCase();
  if (!clean) return '';
  if (!/^[0-9A-F]{64}$/.test(clean)) throw new Error('Fingerprint must be the full 64-character SHA-256 value');
  return clean;
}

export async function computeFingerprint(rawBytes) {
  const digest = await crypto.subtle.digest('SHA-256', rawBytes);
  const bytes = new Uint8Array(digest);
  let hex = '';
  for (let i = 0; i < bytes.length; i++) hex += bytes[i].toString(16).padStart(2, '0').toUpperCase();
  return hex.match(/.{1,4}/g).join(':');
}

export function extractPinnedFingerprintFromHash(hash = (typeof location !== 'undefined' ? location.hash : '')) {
  const m = String(hash || '').match(/(?:^#|&)fp=([A-Fa-f0-9:]+)/);
  return m ? m[1] : '';
}

export function extractPinnedEcdsaFingerprintFromHash(hash = (typeof location !== 'undefined' ? location.hash : '')) {
  const m = String(hash || '').match(/(?:^#|&)ecfp=([A-Fa-f0-9:]+)/);
  return m ? m[1] : '';
}

export class E2EEClient {
  constructor() {
    this.kp = null;
    this.c2hKey = null;
    this.h2cKey = null;
    this.txSeq = 0;
    this.rxSeq = -1;
    this.sas = '';
    this.hostVerified = false;
    this.hostFingerprint = '';
    this.tofuNew = false;
    this.keyChanged = false;
  }

  async init() {
    this.kp = await crypto.subtle.generateKey(
      { name: 'ECDH', namedCurve: 'P-256' },
      true,
      ['deriveBits']
    );
    const raw = await crypto.subtle.exportKey('raw', this.kp.publicKey);
    this.pubRaw = new Uint8Array(raw);
    return b64u(this.pubRaw);
  }

  async completeHandshake(resp, clientId = '', options = {}) {
    if (!resp || !resp.host_eph_pub || !resp.nonce || !resp.host_id_pub || !resp.sig) {
      throw new Error('Host identity key or signature missing from E2EE handshake');
    }

    const hostEphRaw = unb64u(resp.host_eph_pub);
    const nonce = unb64u(resp.nonce);
    const hostIdPubRaw = unb64u(resp.host_id_pub);
    this.hostFingerprint = await computeFingerprint(hostIdPubRaw);

    // 1. Verify host fingerprint against out-of-band #fp= pin OR previously persisted pin (fail closed on unpinned first-time pairing)
    const expectedFp = normalizeFingerprint(options.expectedFingerprint || '');
    const expectedEcFp = normalizeFingerprint(options.expectedEcdsaFingerprint || '');
    const actualFp = normalizeFingerprint(this.hostFingerprint);
    if (expectedFp && expectedFp !== actualFp) {
      throw new Error(`Host identity fingerprint mismatch (expected ${options.expectedFingerprint}, got ${this.hostFingerprint})`);
    }

    const hostId = options.hostId || '';
    const storage = options.storage || (typeof localStorage !== 'undefined' ? localStorage : null);
    const pinKey = hostId ? ('rdx_host_fp_' + hostId) : '';
    const ecPinKey = hostId ? ('rdx_host_ecfp_' + hostId) : '';
    const pinned = (pinKey && storage) ? storage.getItem(pinKey) : null;

    if (pinned && normalizeFingerprint(pinned) !== actualFp && !options.acceptKeyChange) {
      this.keyChanged = true;
      throw new Error(`Host identity key changed! Pinned: ${pinned}, Received: ${this.hostFingerprint}`);
    }
    if (!expectedFp && !pinned) {
      throw new Error('Host fingerprint is required for first-time relay pairing. Open the #fp= pairing link or enter the host fingerprint.');
    }

    // 2. Cryptographically verify host signature (Ed25519 primary, ECDSA P-256 fallback) — fail closed
    const cidBytes = clientId ? new TextEncoder().encode(clientId) : new Uint8Array(0);
    const transcript = new Uint8Array(hostEphRaw.length + this.pubRaw.length + nonce.length + cidBytes.length);
    transcript.set(hostEphRaw, 0);
    transcript.set(this.pubRaw, hostEphRaw.length);
    transcript.set(nonce, hostEphRaw.length + this.pubRaw.length);
    transcript.set(cidBytes, hostEphRaw.length + this.pubRaw.length + nonce.length);

    let verified = false;
    let ed25519Supported = true;
    try {
      const idKey = await crypto.subtle.importKey('raw', hostIdPubRaw, { name: 'Ed25519' }, false, ['verify']);
      const ok = await crypto.subtle.verify({ name: 'Ed25519' }, idKey, unb64u(resp.sig), transcript);
      if (!ok) throw new Error('Host Ed25519 identity signature invalid');
      if (resp.host_ecdsa_pub && resp.ecdsa_bind_sig) {
        const ecRaw = unb64u(resp.host_ecdsa_pub);
        const prefix = new TextEncoder().encode('rdx-ecdsa-bind-v1|');
        const bindMsg = new Uint8Array(prefix.length + ecRaw.length);
        bindMsg.set(prefix, 0);
        bindMsg.set(ecRaw, prefix.length);
        const bindOk = await crypto.subtle.verify({ name: 'Ed25519' }, idKey, unb64u(resp.ecdsa_bind_sig), bindMsg);
        if (!bindOk) throw new Error('Host ECDSA fallback key binding signature invalid');
      }
      verified = true;
    } catch (e) {
      if (e.message && e.message.includes('invalid')) throw e;
      ed25519Supported = false;
    }

    if (!verified && !ed25519Supported) {
      if (resp.host_ecdsa_pub && resp.sig_ecdsa) {
        const ecRaw = unb64u(resp.host_ecdsa_pub);
        const actualEcFp = normalizeFingerprint(await computeFingerprint(ecRaw));
        const pinnedEc = (ecPinKey && storage) ? storage.getItem(ecPinKey) : null;
        if (expectedEcFp && expectedEcFp !== actualEcFp) {
          throw new Error('Host ECDSA fallback fingerprint mismatch');
        }
        if (pinnedEc && normalizeFingerprint(pinnedEc) !== actualEcFp && !options.acceptKeyChange) {
          this.keyChanged = true;
          throw new Error('Host ECDSA fallback identity key changed!');
        }
        if (!expectedEcFp && !pinnedEc) {
          throw new Error('Trusted ECDSA fallback fingerprint required when browser lacks Ed25519');
        }
        const ecKey = await crypto.subtle.importKey(
          'raw', ecRaw, { name: 'ECDSA', namedCurve: 'P-256' }, false, ['verify']
        );
        const ecOk = await crypto.subtle.verify(
          { name: 'ECDSA', hash: 'SHA-256' }, ecKey, unb64u(resp.sig_ecdsa), transcript
        );
        if (!ecOk) throw new Error('Host ECDSA identity signature invalid');
        if (ecPinKey && storage && (!pinnedEc || options.acceptKeyChange)) {
          storage.setItem(ecPinKey, await computeFingerprint(ecRaw));
        }
        verified = true;
      }
    }

    if (pinKey && storage && (!pinned || options.acceptKeyChange)) {
      storage.setItem(pinKey, this.hostFingerprint);
      if (!pinned) this.tofuNew = true;
    }

    if (!verified) {
      throw new Error('Host identity signature could not be verified by this browser');
    }
    this.hostVerified = true;

    // 4. Derive shared ECDH secret & directional AES-256-GCM keys
    const hostPub = await crypto.subtle.importKey(
      'raw', hostEphRaw, { name: 'ECDH', namedCurve: 'P-256' }, false, []
    );
    const sharedBits = await crypto.subtle.deriveBits(
      { name: 'ECDH', public: hostPub }, this.kp.privateKey, 256
    );
    const sharedBytes = new Uint8Array(sharedBits);

    const saltInput = new Uint8Array(nonce.length + this.pubRaw.length + hostEphRaw.length);
    saltInput.set(nonce, 0);
    saltInput.set(this.pubRaw, nonce.length);
    saltInput.set(hostEphRaw, nonce.length + this.pubRaw.length);
    const salt = await crypto.subtle.digest('SHA-256', saltInput);

    const ikm = await crypto.subtle.importKey('raw', sharedBits, 'HKDF', false, ['deriveKey']);
    const enc = new TextEncoder();
    this.h2cKey = await crypto.subtle.deriveKey(
      { name: 'HKDF', hash: 'SHA-256', salt, info: enc.encode('rdx-e2ee-h2c-v1') },
      ikm, { name: 'AES-GCM', length: 256 }, false, ['decrypt']
    );
    this.c2hKey = await crypto.subtle.deriveKey(
      { name: 'HKDF', hash: 'SHA-256', salt, info: enc.encode('rdx-e2ee-c2h-v1') },
      ikm, { name: 'AES-GCM', length: 256 }, false, ['encrypt']
    );

    // 5. Compute 6-digit SAS locally from shared secret & transcript (never trust server-sent SAS)
    const sasInput = new Uint8Array(sharedBytes.length + hostEphRaw.length + this.pubRaw.length + nonce.length);
    sasInput.set(sharedBytes, 0);
    sasInput.set(hostEphRaw, sharedBytes.length);
    sasInput.set(this.pubRaw, sharedBytes.length + hostEphRaw.length);
    sasInput.set(nonce, sharedBytes.length + hostEphRaw.length + this.pubRaw.length);
    const sasHash = await crypto.subtle.digest('SHA-256', sasInput);
    const sasNum = new DataView(sasHash).getUint32(0, false) % 1000000;
    const localSas = String(sasNum).padStart(6, '0');
    if (resp.sas && resp.sas !== localSas) {
      throw new Error('E2EE SAS verification mismatch — possible relay MitM');
    }
    this.sas = localSas;
    return this.sas;
  }

  async encrypt(obj) {
    const seq = this.txSeq++;
    const iv = new Uint8Array(12);
    new DataView(iv.buffer).setBigUint64(0, BigInt(seq), false);
    crypto.getRandomValues(iv.subarray(8));
    const aad = iv.slice(0, 8);
    const pt = new TextEncoder().encode(JSON.stringify(obj));
    const ct = await crypto.subtle.encrypt({ name: 'AES-GCM', iv, additionalData: aad }, this.c2hKey, pt);
    return JSON.stringify({ t: 'e2ee_frame', seq, iv: bytesToB64(iv), ct: bytesToB64(new Uint8Array(ct)) });
  }

  async decrypt(frame) {
    const seq = Number(frame.seq);
    if (seq <= this.rxSeq) throw new Error('E2EE replay detected');
    const iv = b64ToBytes(frame.iv);
    const ct = b64ToBytes(frame.ct);
    if (iv.length !== 12) throw new Error('Invalid IV length');
    const viewSeq = Number(new DataView(iv.buffer).getBigUint64(0, false));
    if (viewSeq !== seq) throw new Error('E2EE nonce mismatch');
    const aad = iv.slice(0, 8);
    const pt = await crypto.subtle.decrypt({ name: 'AES-GCM', iv, additionalData: aad }, this.h2cKey, ct);
    this.rxSeq = seq;
    return JSON.parse(new TextDecoder().decode(pt));
  }
}

export class E2EERelayTransport {
  constructor() {
    this.ws = null;
    this.e2ee = null;
    this.clientId = '';
    this.hostId = '';
    this.listeners = new Set();
    this._vncSock = null;
    this.onapproval = null;
  }

  async connect(hostId, expectedFp = '', expectedEcFp = '') {
    this.hostId = hostId;
    const pinFp = expectedFp || extractPinnedFingerprintFromHash();
    const pinEcFp = expectedEcFp || extractPinnedEcdsaFingerprintFromHash();
    const tkRes = await fetch(`/r/${encodeURIComponent(hostId)}/ticket`, { method: 'POST', headers: { 'X-RDX': '1' } });
    if (!tkRes.ok) {
      const err = await tkRes.json().catch(() => ({}));
      throw new Error(err.error || 'Host is offline or unavailable on relay');
    }
    const { ticket } = await tkRes.json();

    const wsProto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${wsProto}//${location.host}/relay/client/${encodeURIComponent(hostId)}?ticket=${encodeURIComponent(ticket)}`;

    this.e2ee = new E2EEClient();
    const clientPub = await this.e2ee.init();

    return new Promise((resolve, reject) => {
      const ws = new WebSocket(wsUrl);
      this.ws = ws;
      let handshakeDone = false;

      ws.onerror = () => reject(new Error('Relay WebSocket connection failed'));
      ws.onclose = ev => {
        if (!handshakeDone) reject(new Error('Relay closed during handshake (' + ev.code + ')'));
        if (this._vncSock) this._vncSock._handleClose(ev);
      };
      ws.onmessage = async ev => {
        const msg = JSON.parse(ev.data);
        if (msg.t === 'relay_error') {
          if (!handshakeDone) reject(new Error(msg.error || 'Relay error'));
          if (this._vncSock) this._vncSock._handleClose({ code: 4000, reason: msg.error });
          return;
        }
        if (msg.t === 'relay_paired') {
          this.clientId = msg.client_id;
          ws.send(JSON.stringify({ t: 'e2ee_hello', client_eph_pub: clientPub }));
          return;
        }
        if (msg.t === 'e2ee_welcome') {
          try {
            await this.e2ee.completeHandshake(msg, this.clientId, {
              expectedFingerprint: pinFp,
              expectedEcdsaFingerprint: pinEcFp,
              hostId: this.hostId,
            });
            handshakeDone = true;
            resolve(this.e2ee.sas);
          } catch (ex) {
            ws.close();
            reject(ex);
          }
          return;
        }
        if (msg.t === 'e2ee_frame') {
          try {
            const inner = await this.e2ee.decrypt(msg);
            if (inner.t === 'vnc_data' && this._vncSock) {
              this._vncSock._deliver(b64ToBytes(inner.b64));
            } else if (inner.t === 'vnc_closed' && this._vncSock) {
              this._vncSock._handleClose({ code: 1000, reason: 'VNC ended' });
            } else {
              for (const fn of this.listeners) fn(inner);
            }
          } catch (ex) {
            ws.close();
          }
        }
      };
    });
  }

  async sendEncrypted(obj) {
    if (!this.ws || this.ws.readyState !== 1) throw new Error('Relay not connected');
    this.ws.send(await this.e2ee.encrypt(obj));
  }

  request(obj, expectType, timeoutMs = 10000) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { this.listeners.delete(onMsg); reject(new Error('Request timed out')); }, timeoutMs);
      const onMsg = inner => {
        if (inner.t === expectType || inner.t === 'error') {
          clearTimeout(timer);
          this.listeners.delete(onMsg);
          if (inner.t === 'error') reject(new Error(inner.error || 'Host error'));
          else resolve(inner);
        }
      };
      this.listeners.add(onMsg);
      this.sendEncrypted(obj).catch(err => { clearTimeout(timer); this.listeners.delete(onMsg); reject(err); });
    });
  }

  async authenticate(username, password, totpCode = '') {
    const res = await this.request({ t: 'auth_login', username, password, totp_code: totpCode }, 'auth_result');
    return res;
  }

  createVncSocket(callbacks = {}) {
    const transport = this;
    const onApproval = callbacks.onapproval || this.onapproval;
    const earlyFrames = [];
    let approvalPending = false;
    let settled = false;
    let timer = null;

    const cleanup = () => {
      if (timer) { clearTimeout(timer); timer = null; }
      transport.listeners.delete(onMsg);
    };

    const fail = (err, ev = null) => {
      if (settled) return;
      settled = true;
      approvalPending = false;
      cleanup();
      sock.readyState = 3;
      if (transport._vncSock === sock) transport._vncSock = null;
      if (sock.onerror) sock.onerror(err);
      if (sock.onclose) sock.onclose(ev || { code: 4000, reason: err?.message || 'Desktop connection failed' });
    };

    const sock = {
      binaryType: 'arraybuffer',
      bufferedAmount: 0,
      protocol: 'binary',
      readyState: 0,
      onopen: null,
      onmessage: null,
      onclose: null,
      onerror: null,
      send(data) {
        if (this.readyState !== 1) return;
        const bytes = data instanceof ArrayBuffer ? new Uint8Array(data) : new Uint8Array(data.buffer || data, data.byteOffset || 0, data.byteLength || data.length);
        transport.sendEncrypted({ t: 'vnc_data', b64: bytesToB64(bytes) }).catch(() => {});
      },
      close() {
        const wasPending = approvalPending;
        const wasOpen = this.readyState === 1;
        settled = true;
        approvalPending = false;
        cleanup();
        this.readyState = 3;
        if (transport._vncSock === sock) transport._vncSock = null;
        if (wasPending) {
          transport.sendEncrypted({ t: 'vnc_cancel_approval' }).catch(() => {});
        } else if (wasOpen) {
          transport.sendEncrypted({ t: 'vnc_stop' }).catch(() => {});
        }
        if (this.onclose) this.onclose({ code: 1000, wasClean: true });
      },
      _deliver(bytes) {
        const buf = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
        if (this.readyState === 0) {
          earlyFrames.push(buf);
        } else if (this.readyState === 1 && this.onmessage) {
          this.onmessage({ data: buf });
        }
      },
      _handleClose(ev) {
        if (!settled && this.readyState === 0) {
          fail(new Error(approvalPending ? 'Host disconnected while awaiting approval' : 'Relay disconnected before desktop ready'), ev);
          return;
        }
        settled = true;
        approvalPending = false;
        cleanup();
        this.readyState = 3;
        if (transport._vncSock === sock) transport._vncSock = null;
        if (this.onclose) this.onclose(ev);
      },
    };

    const setWaitTimer = (ms, msg) => {
      if (timer) clearTimeout(timer);
      timer = setTimeout(() => fail(new Error(msg)), ms);
    };

    const onMsg = inner => {
      if (inner.t === 'vnc_approval_required') {
        approvalPending = true;
        const expSec = Number(inner.expires_in || 60);
        setWaitTimer((expSec + 5) * 1000, 'Desktop approval request timed out');
        if (onApproval) onApproval({ status: 'pending', request_id: inner.request_id, expires_in: expSec, message: inner.error || 'Waiting for host owner approval' });
        return;
      }
      if (inner.t === 'vnc_approval_result') {
        approvalPending = false;
        if (!inner.approved) {
          const reason = inner.error || (inner.status === 'expired' ? 'Desktop approval request expired' : 'Host owner denied the desktop connection request.');
          if (onApproval) onApproval({ status: inner.status || 'rejected', request_id: inner.request_id, message: reason });
          fail(new Error(reason));
          return;
        }
        setWaitTimer(15000, 'Desktop connection timed out after approval');
        if (onApproval) onApproval({ status: 'approved', request_id: inner.request_id });
        return;
      }
      if (inner.t === 'vnc_ready') {
        settled = true;
        approvalPending = false;
        cleanup();
        sock._vncPassword = inner.password || '';
        sock.readyState = 1;
        if (sock.onopen) sock.onopen();
        while (earlyFrames.length && sock.readyState === 1 && sock.onmessage) {
          sock.onmessage({ data: earlyFrames.shift() });
        }
        return;
      }
      if (inner.t === 'vnc_error' || inner.t === 'error') {
        fail(new Error(inner.error || 'Desktop unavailable'));
      }
    };

    this._vncSock = sock;
    this.listeners.add(onMsg);
    setWaitTimer(12000, 'Desktop start request timed out');
    this.sendEncrypted({ t: 'vnc_start' }).catch(err => fail(err));
    return sock;
  }
}
