const API = "/api/v1";

const chatArea  = document.getElementById('chatArea');
const emptyState = document.getElementById('emptyState');
const msgInput  = document.getElementById('msgInput');

let sessionId = null;
let sessionReady = null;       // promise resolved once the session exists
let pendingFile = null;        // File object selected via paperclip
let pendingFileType = null;    // 'image' | 'video'
let completed = false;

window.addEventListener('DOMContentLoaded', () => {
  sessionReady = startSession();
});

msgInput.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
});

function hideEmpty() {
  if (emptyState) emptyState.style.display = 'none';
}

function addMsg(text, role) {
  hideEmpty();
  const row = document.createElement('div');
  row.className = `msg ${role}`;

  if (role === 'bot') {
    const av = document.createElement('div');
    av.className = 'msg-avatar';
    av.textContent = 'J';
    row.appendChild(av);
  }

  const bubble = document.createElement('div');
  bubble.className = 'msg-bubble';
  bubble.textContent = text;
  row.appendChild(bubble);

  chatArea.appendChild(row);
  chatArea.scrollTop = chatArea.scrollHeight;
}

const sleep = ms => new Promise(r => setTimeout(r, ms));

// Render a bot reply as ONE bubble per paragraph (split on blank line),
// with a brief delay between bubbles so it reads as separate messages.
async function addBotReply(text) {
  const parts = String(text || '').split(/\n\s*\n/).map(s => s.trim()).filter(Boolean);
  for (let i = 0; i < parts.length; i++) {
    addMsg(parts[i], 'bot');
    if (i < parts.length - 1) await sleep(450);
  }
}

// Decode base64 PDF, drop a download link bubble, and auto-trigger the download.
// The Blob URL is revoked when the tab closes, so the PDF doesn't linger.
function offerPdfDownload(b64, sid) {
  try {
    const bin = atob(b64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const blob = new Blob([bytes], { type: 'application/pdf' });
    const url = URL.createObjectURL(blob);
    const filename = `EU-Accident-Report-${sid || 'report'}.pdf`;

    // Auto-download
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();

    // Also drop a clickable bubble in the chat in case the auto-download was
    // blocked or the user wants to re-open it.
    hideEmpty();
    const row = document.createElement('div');
    row.className = 'msg bot';
    const av = document.createElement('div');
    av.className = 'msg-avatar';
    av.textContent = 'J';
    row.appendChild(av);
    const bubble = document.createElement('div');
    bubble.className = 'msg-bubble';
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.target = '_blank';
    link.textContent = `Download your filled report (${filename}) please.`;
    link.style.color = 'inherit';
    link.style.textDecoration = 'underline';
    bubble.appendChild(link);
    row.appendChild(bubble);
    chatArea.appendChild(row);
    chatArea.scrollTop = chatArea.scrollHeight;

    // Free the Blob when the tab is closed.
    window.addEventListener('beforeunload', () => URL.revokeObjectURL(url), { once: true });
  } catch (e) {
    addMsg(`Could not decode the PDF, please ask 'send me my report' please. (${e.message})`, 'bot');
  }
}

function showTyping() {
  const row = document.createElement('div');
  row.className = 'msg bot';
  row.id = 'typing';

  const av = document.createElement('div');
  av.className = 'msg-avatar';
  av.textContent = 'J';
  row.appendChild(av);

  const bubble = document.createElement('div');
  bubble.className = 'msg-bubble typing';
  bubble.innerHTML = '<span></span><span></span><span></span>';
  row.appendChild(bubble);

  chatArea.appendChild(row);
  chatArea.scrollTop = chatArea.scrollHeight;
  return row;
}

async function startSession() {
  try {
    const fd = new FormData();
    const res = await fetch(`${API}/chat/sessions`, { method: 'POST', body: fd });
    if (!res.ok) throw new Error(`HTTP ${res.status}: ${await res.text()}`);
    const data = await res.json();
    sessionId = data.session_id;
    if (data.message) await addBotReply(data.message);
  } catch (e) {
    addMsg(`Could not start session: ${e.message}`, 'bot');
  }
}

async function sendMessage() {
  if (completed) return;

  const text = msgInput.value.trim();
  if (!text && !pendingFile) return;
  msgInput.value = '';

  if (text) addMsg(text, 'user');
  if (pendingFile) addMsg(`📎 ${pendingFile.name}`, 'user');

  const typingEl = showTyping();
  const fileForRequest = pendingFile;
  const fileTypeForRequest = pendingFileType;
  pendingFile = null;
  pendingFileType = null;
  msgInput.placeholder = 'Tell me what happened';

  try {
    if (!sessionId) await sessionReady;
    if (!sessionId) throw new Error('Session not initialized');

    const fd = new FormData();
    if (text) fd.append('text', text);
    if (fileForRequest) fd.append(fileTypeForRequest, fileForRequest);

    const res = await fetch(`${API}/chat/sessions/${sessionId}/message`, {
      method: 'POST',
      body: fd,
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}: ${await res.text()}`);
    const data = await res.json();

    typingEl.remove();
    await addBotReply(data.assistant_reply);

    // Server-generated PDF arrives as base64 in `report_pdf_b64`. The PDF only
    // exists on this client until the tab closes — server keeps only JSON.
    if (data.report_pdf_b64) {
      offerPdfDownload(data.report_pdf_b64, sessionId);
    }

    if (data.completed) {
      completed = true;
      addMsg('Report complete and saved please.', 'bot');
      msgInput.disabled = true;
      msgInput.placeholder = 'Report submitted';
    }
  } catch (e) {
    typingEl.remove();
    addMsg(`Error: ${e.message}`, 'bot');
  }
}

function handleMic() {
  msgInput.placeholder = 'Voice input not yet wired';
  setTimeout(() => {
    if (!pendingFile && !completed) msgInput.placeholder = 'Tell me what happened';
  }, 1500);
}

function handleAttach() {
  const input = document.createElement('input');
  input.type = 'file';
  input.accept = 'image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/x-msvideo';
  input.onchange = e => {
    const file = e.target.files[0];
    if (!file) return;
    pendingFile = file;
    pendingFileType = file.type.startsWith('video/') ? 'video' : 'image';
    msgInput.placeholder = `📎 ${file.name} attached — type a note (optional) and send`;
  };
  input.click();
}
