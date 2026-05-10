/* ============================================================
   RAG Q&A System — Frontend Application
   Dashboard-style three-column SPA
   ============================================================ */

// --- State ---
const state = {
  documents: [],
  stats: null,
  sources: [],
  isLoading: false
};

// --- DOM References ---
const $ = function(sel) { return document.querySelector(sel); };
const $$ = function(sel) { return document.querySelectorAll(sel); };

// Header
const headerDot = $('#header-dot');
const headerStatusText = $('#header-status-text');
const headerAddress = $('#header-address');

// Sidebar
const sidebarStats = $('#sidebar-stats');
const statDocuments = $('#stat-documents');
const statChunks = $('#stat-chunks');
const statLlm = $('#stat-llm');
const statDb = $('#stat-db');
const uploadZone = $('#upload-zone');
const fileInput = $('#file-input');
const btnSelectFiles = $('#btn-select-files');
const btnImportFolder = $('#btn-import-folder');
const docList = $('#doc-list');
const docEmpty = $('#doc-empty');

// Chat
const chatWelcome = $('#chat-welcome');
const chatMessages = $('#chat-messages');
const chatInput = $('#chat-input');
const btnSend = $('#btn-send');
const topkSlider = $('#topk-slider');
const topkValue = $('#topk-value');
const chatHints = $$('.chat-hint');

// Source Panel
const sourcePanelList = $('#source-panel-list');
const sourcePanelEmpty = $('#source-panel-empty');
const sourceCount = $('#source-count');

// Templates
const tmplSourceCard = $('#tmpl-source-card');
const tmplMsgAi = $('#tmpl-msg-ai');
const tmplMsgUser = $('#tmpl-msg-user');

// Mobile
const sidebarOverlay = $('#sidebar-overlay');
const sidebar = $('#sidebar');

// --- Utility Functions ---

function escHtml(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

function scoreLevel(score) {
  if (score >= 0.70) return 'strong';
  if (score >= 0.30) return 'mid';
  return 'weak';
}

function scoreLabel(level) {
  if (level === 'strong') return '强相关';
  if (level === 'mid') return '中等';
  return '弱引用';
}

function ringClass(level) {
  if (level === 'strong') return 'ring-high';
  if (level === 'mid') return 'ring-mid';
  return 'ring-low';
}

function badgeClass(level) {
  if (level === 'strong') return 'badge-strong';
  if (level === 'mid') return 'badge-mid';
  return 'badge-weak';
}

// --- API Helper ---

async function api(path, options) {
  if (!options) options = {};
  const url = path;
  if (!(options.body instanceof FormData)) {
    if (!options.headers) {
      options.headers = {};
    }
    options.headers['Content-Type'] = 'application/json';
  }
  const res = await fetch(url, options);
  if (!res.ok) {
    let errMsg = '请求失败: ' + res.status + ' ' + res.statusText;
    try {
      const errBody = await res.json();
      if (errBody.detail) errMsg = errBody.detail;
      else if (errBody.message) errMsg = errBody.message;
    } catch (e) {
      // ignore parse error, use default
    }
    throw new Error(errMsg);
  }
  return res.json();
}

// --- Markdown Renderer ---

function renderMarkdown(text) {
  if (!text) return '';
  var html = escHtml(text);

  // Fenced code blocks (``` ... ```)
  html = html.replace(/```(\w*)\n?([\s\S]*?)```/g, function(match, lang, code) {
    return '<pre><code>' + code.trim() + '</code></pre>';
  });

  // Inline code (`code`)
  html = html.replace(/`([^`]+)`/g, '<code>$1</code>');

  // Bold (**text** or __text__)
  html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  html = html.replace(/__([^_]+)__/g, '<strong>$1</strong>');

  // Italic (*text* or _text_) -- do after bold to avoid conflict
  html = html.replace(/\*([^*]+)\*/g, '<em>$1</em>');
  html = html.replace(/_([^_]+)_/g, '<em>$1</em>');

  // Headings, lists -- process line by line
  var lines = html.split('\n');
  var processed = [];
  for (var i = 0; i < lines.length; i++) {
    var line = lines[i];
    if (line.match(/^### (.+)/)) {
      line = '<h3>' + line.replace(/^### /, '') + '</h3>';
    } else if (line.match(/^## (.+)/)) {
      line = '<h2>' + line.replace(/^## /, '') + '</h2>';
    } else if (line.match(/^# (.+)/)) {
      line = '<h1>' + line.replace(/^# /, '') + '</h1>';
    } else if (line.match(/^[-*] (.+)/)) {
      line = '<li>' + line.replace(/^[-*] /, '') + '</li>';
    } else if (line.match(/^\d+\. (.+)/)) {
      line = '<li>' + line.replace(/^\d+\. /, '') + '</li>';
    }
    processed.push(line);
  }

  // Wrap consecutive <li> items in <ul> or <ol>
  var result = [];
  var j = 0;
  while (j < processed.length) {
    var cur = processed[j];
    if (cur.indexOf('<li>') === 0) {
      var listItems = [];
      while (j < processed.length && processed[j].indexOf('<li>') === 0) {
        listItems.push(processed[j]);
        j++;
      }
      // Detect ordered vs unordered from original lines
      var rawLine = lines[j - listItems.length];
      var isOrdered = rawLine && rawLine.match(/^\d+\. /);
      var tag = isOrdered ? 'ol' : 'ul';
      result.push('<' + tag + '>' + listItems.join('') + '</' + tag + '>');
    } else {
      // Wrap non-empty non-tag lines in <p>
      if (cur.trim() !== '' &&
          !cur.match(/^<h[123]>/) &&
          !cur.match(/^<\/?(ul|ol|li|pre)>/)) {
        cur = '<p>' + cur + '</p>';
      }
      result.push(cur);
      j++;
    }
  }

  return result.join('\n');
}

// --- Loading Dots ---

function createLoadingDots() {
  var wrapper = document.createElement('div');
  wrapper.className = 'loading-dots';
  for (var i = 0; i < 3; i++) {
    var dot = document.createElement('span');
    dot.className = 'loading-dot';
    wrapper.appendChild(dot);
  }
  return wrapper;
}

// --- Shimmer Skeleton ---

function createSkeletonMessage() {
  var div = document.createElement('div');
  div.className = 'message message-ai';
  div.innerHTML = '<div class="message-avatar shimmer skeleton-avatar"></div>' +
    '<div class="message-body" style="min-width:200px;">' +
    '<div class="shimmer skeleton-line" style="width:80%;"></div>' +
    '<div class="shimmer skeleton-line" style="width:95%;"></div>' +
    '<div class="shimmer skeleton-line" style="width:50%;"></div>' +
    '<div class="shimmer skeleton-line-sm" style="width:30%;"></div>' +
    '</div>';
  return div;
}

// --- Stats ---

async function refreshStats() {
  try {
    var data = await api('/api/stats');
    state.stats = data;

    // Update header dot
    if (data.llm_configured) {
      headerDot.classList.add('connected');
      headerStatusText.textContent = data.llm_model || 'LLM 已连接';
    } else {
      headerDot.classList.remove('connected');
      headerStatusText.textContent = 'LLM 未配置';
    }

    // Update header address
    headerAddress.textContent = window.location.origin;

    // Update stat cards
    statDocuments.querySelector('.stat-value').textContent = data.documents != null ? data.documents : '--';
    statChunks.querySelector('.stat-value').textContent = data.chunks != null ? data.chunks : '--';
    statLlm.querySelector('.stat-value').textContent = (data.llm_model || (data.llm_configured ? '就绪' : '离线'));
    statDb.querySelector('.stat-value').textContent = data.embedding_dim || '--';

  } catch (err) {
    console.error('Failed to refresh stats:', err);
    headerStatusText.textContent = '连接失败';
    headerDot.classList.remove('connected');
  }
}

// --- Documents ---

async function refreshDocuments() {
  try {
    var docs = await api('/api/documents');
    state.documents = docs || [];
    renderDocumentList();
  } catch (err) {
    console.error('Failed to refresh documents:', err);
  }
}

function renderDocumentList() {
  docList.innerHTML = '';

  if (state.documents.length === 0) {
    docEmpty.style.display = 'block';
    return;
  }

  docEmpty.style.display = 'none';

  state.documents.forEach(function(doc) {
    var li = document.createElement('li');
    li.className = 'doc-item';

    var nameSpan = document.createElement('span');
    nameSpan.className = 'doc-item-name';
    nameSpan.textContent = doc.filename || doc.id;
    nameSpan.title = doc.filename || doc.id;

    var metaSpan = document.createElement('span');
    metaSpan.className = 'doc-item-meta';
    metaSpan.textContent = (doc.chunks_count != null ? doc.chunks_count : '?') + ' 块';

    var delBtn = document.createElement('button');
    delBtn.className = 'doc-item-delete';
    delBtn.innerHTML = '&#10799;';
    delBtn.title = '删除文档';
    delBtn.addEventListener('click', function(e) {
      e.stopPropagation();
      deleteDocument(doc.id, doc.filename);
    });

    li.appendChild(nameSpan);
    li.appendChild(metaSpan);
    li.appendChild(delBtn);
    docList.appendChild(li);
  });
}

async function deleteDocument(id, filename) {
  var name = filename || id;
  var confirmed = confirm('确定要删除 "' + name + '" 吗？\n此操作不可撤销，将同时删除所有关联的文本块。');
  if (!confirmed) return;

  try {
    var result = await api('/api/documents/' + encodeURIComponent(id), { method: 'DELETE' });
    console.log('Deleted:', result);
    await refreshDocuments();
    await refreshStats();
  } catch (err) {
    console.error('Failed to delete document:', err);
    alert('删除失败: ' + err.message);
  }
}

// --- Upload ---

function triggerFileSelect() {
  fileInput.click();
}

function setupUpload() {
  // Click on upload zone
  uploadZone.addEventListener('click', function() {
    fileInput.click();
  });

  // Button: select files
  btnSelectFiles.addEventListener('click', function(e) {
    e.stopPropagation();
    fileInput.click();
  });

  // File input change
  fileInput.addEventListener('change', function() {
    if (fileInput.files.length > 0) {
      uploadFiles(fileInput.files);
      fileInput.value = '';
    }
  });

  // Drag and drop
  uploadZone.addEventListener('dragover', function(e) {
    e.preventDefault();
    e.stopPropagation();
    uploadZone.classList.add('drag-over');
  });

  uploadZone.addEventListener('dragleave', function(e) {
    e.preventDefault();
    e.stopPropagation();
    uploadZone.classList.remove('drag-over');
  });

  uploadZone.addEventListener('drop', function(e) {
    e.preventDefault();
    e.stopPropagation();
    uploadZone.classList.remove('drag-over');
    if (e.dataTransfer.files.length > 0) {
      uploadFiles(e.dataTransfer.files);
    }
  });

  // Import folder button
  btnImportFolder.addEventListener('click', async function(e) {
    e.stopPropagation();
    await importSourceFolder();
  });
}

async function uploadFiles(files) {
  if (!files || files.length === 0) return;

  var formData = new FormData();
  for (var i = 0; i < files.length; i++) {
    formData.append('files', files[i]);
  }

  try {
    var result = await api('/api/documents/upload', {
      method: 'POST',
      body: formData
    });

    console.log('Upload result:', result);

    var results = result.results || [];
    var successCount = results.filter(function(r) { return !r.error && !r.skipped; }).length;
    var errorCount = results.filter(function(r) { return r.error; }).length;
    var skipCount = results.filter(function(r) { return r.skipped; }).length;

    var msg = '上传完成: ' + successCount + ' 个成功';
    if (errorCount > 0) msg += ', ' + errorCount + ' 个失败';
    if (skipCount > 0) msg += ', ' + skipCount + ' 个跳过';
    if (errorCount > 0) {
      var errDetails = results.filter(function(r) { return r.error; }).map(function(r) {
        return r.filename + ': ' + r.error;
      }).join('\n');
      msg += '\n\n错误详情:\n' + errDetails;
    }
    alert(msg);

    await refreshDocuments();
    await refreshStats();
  } catch (err) {
    console.error('Upload failed:', err);
    alert('上传失败: ' + err.message);
  }
}

async function importSourceFolder() {
  try {
    var result = await api('/api/ingest/source-folder', { method: 'POST' });
    console.log('Import result:', result);

    var results = result.results || [];
    var successCount = results.filter(function(r) { return !r.error && !r.skipped; }).length;
    var errorCount = results.filter(function(r) { return r.error; }).length;
    var skipCount = results.filter(function(r) { return r.skipped; }).length;

    var msg = '文件夹导入完成: ' + successCount + ' 个成功';
    if (errorCount > 0) msg += ', ' + errorCount + ' 个失败';
    if (skipCount > 0) msg += ', ' + skipCount + ' 个跳过';
    alert(msg);

    await refreshDocuments();
    await refreshStats();
  } catch (err) {
    console.error('Import folder failed:', err);
    alert('导入文件夹失败: ' + err.message);
  }
}

// --- Chat ---

async function sendMessage(question) {
  if (state.isLoading) return;
  if (!question || !question.trim()) return;

  question = question.trim();
  state.isLoading = true;

  chatWelcome.classList.add('hidden');
  chatMessages.classList.remove('hidden');

  appendUserMessage(question);
  chatInput.value = '';
  chatInput.style.height = 'auto';
  scrollChatToBottom();

  var aiMsgEl = appendAiPlaceholder();
  var bodyEl = aiMsgEl.querySelector('.message-body');
  var topK = parseInt(topkSlider.value) || 5;

  try {
    var response = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: question, top_k: topK })
    });

    var reader = response.body.getReader();
    var decoder = new TextDecoder();
    var answerText = '';
    var buffer = '';

    while (true) {
      var { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      var lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (var i = 0; i < lines.length; i++) {
        var line = lines[i].trim();
        if (!line.startsWith('data: ')) continue;
        var dataStr = line.slice(6);
        if (dataStr === '[DONE]') continue;
        try {
          var event = JSON.parse(dataStr);
          if (event.type === 'sources') {
            state.sources = event.data || [];
            renderSources(state.sources);
          } else if (event.type === 'token') {
            answerText += event.data;
            bodyEl.innerHTML = renderMarkdown(answerText);
            scrollChatToBottom();
          }
        } catch (e) {}
      }
    }
    if (!answerText) bodyEl.innerHTML = '<p>未收到回答</p>';
  } catch (err) {
    console.error('Chat failed:', err);
    bodyEl.innerHTML = '<p style="color:#ef4444;">请求失败: ' + escHtml(err.message) + '</p>';
  } finally {
    state.isLoading = false;
  }
}

function appendUserMessage(text) {
  var clone = tmplMsgUser.content.cloneNode(true);
  var bodyEl = clone.querySelector('.message-body');
  bodyEl.textContent = text;
  chatMessages.appendChild(clone);
}

function appendAiPlaceholder() {
  var clone = tmplMsgAi.content.cloneNode(true);
  var bodyEl = clone.querySelector('.message-body');
  bodyEl.innerHTML = '';
  bodyEl.appendChild(createLoadingDots());
  chatMessages.appendChild(clone);
  return chatMessages.lastElementChild;
}

function scrollChatToBottom() {
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

// Textarea auto-resize
function setupTextareaAutoResize() {
  chatInput.addEventListener('input', function() {
    chatInput.style.height = 'auto';
    chatInput.style.height = Math.min(chatInput.scrollHeight, 120) + 'px';
  });
}

// --- Source Panel ---

function renderSources(sources) {
  sourcePanelList.innerHTML = '';
  sourceCount.textContent = sources ? sources.length : 0;

  if (!sources || sources.length === 0) {
    sourcePanelEmpty.style.display = 'block';
    return;
  }

  sourcePanelEmpty.style.display = 'none';

  sources.forEach(function(src) {
    var score = typeof src.score === 'number' ? src.score : 0;
    var pct = score * 100;
    var deg = pct * 3.6;
    var level = scoreLevel(score);
    var label = scoreLabel(level);

    var clone = tmplSourceCard.content.cloneNode(true);

    // Ring gauge
    var ring = clone.querySelector('.source-card-ring');
    ring.classList.add(ringClass(level));
    ring.style.setProperty('--ring-deg', deg + 'deg');

    var ringScore = clone.querySelector('.source-card-ring-score');
    ringScore.textContent = Math.round(pct) + '%';

    // Info
    var nameEl = clone.querySelector('.source-card-name');
    nameEl.textContent = src.source || src.chunk_id || 'Unknown';
    nameEl.title = src.source || src.chunk_id || 'Unknown';

    var textEl = clone.querySelector('.source-card-text');
    textEl.textContent = src.text || '';

    // Badge
    var badgeEl = clone.querySelector('.source-card-badge');
    badgeEl.textContent = label;
    badgeEl.classList.add(badgeClass(level));

    // Click card to preview full text
    var card = clone.querySelector('.source-card');
    card.style.cursor = 'pointer';
    card.title = '点击查看完整原文';
    card.addEventListener('click', function() {
      var textDiv = this.querySelector('.source-card-text');
      if (textDiv.classList.contains('expanded')) {
        textDiv.classList.remove('expanded');
        textDiv.textContent = (src.text || '').substring(0, 200);
      } else {
        textDiv.classList.add('expanded');
        textDiv.textContent = src.text || '';
      }
    });

    sourcePanelList.appendChild(clone);
  });
}

// --- Initialize & Event Binding ---

function refreshAll() {
  refreshStats();
  refreshDocuments();
}

function bindEvents() {
  // Send button
  btnSend.addEventListener('click', function() {
    sendMessage(chatInput.value);
  });

  // Enter key (Shift+Enter for newline)
  chatInput.addEventListener('keydown', function(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage(chatInput.value);
    }
  });

  // Top-K slider
  topkSlider.addEventListener('input', function() {
    topkValue.textContent = topkSlider.value;
  });

  // Hint buttons
  chatHints.forEach(function(btn) {
    btn.addEventListener('click', function() {
      var q = btn.getAttribute('data-question');
      if (q) sendMessage(q);
    });
  });

  // Mobile sidebar overlay click to close
  sidebarOverlay.addEventListener('click', function() {
    closeSidebar();
  });
}

// Mobile sidebar helpers
function toggleSidebar() {
  sidebar.classList.toggle('open');
  sidebarOverlay.classList.toggle('show');
}

function closeSidebar() {
  sidebar.classList.remove('open');
  sidebarOverlay.classList.remove('show');
}

// Dynamic hamburger button for mobile
function setupMobileToggle() {
  var mql = window.matchMedia('(max-width: 767px)');

  var hamburger = null;

  function handleChange(e) {
    if (e.matches) {
      if (!hamburger) {
        hamburger = document.createElement('button');
        hamburger.id = 'hamburger-btn';
        hamburger.innerHTML = '&#9776;';
        hamburger.style.cssText = 'background:none;border:none;color:#fff;font-size:20px;cursor:pointer;padding:0;line-height:1;';
        hamburger.title = '菜单';
        hamburger.addEventListener('click', function(ev) {
          ev.stopPropagation();
          toggleSidebar();
        });
        var headerLeft = document.querySelector('.header-left');
        headerLeft.insertBefore(hamburger, headerLeft.firstChild);
      }
    } else {
      if (hamburger) {
        hamburger.remove();
        hamburger = null;
      }
      closeSidebar();
    }
  }

  mql.addEventListener('change', handleChange);
  handleChange(mql);
}

// --- Boot ---

function init() {
  bindEvents();
  setupUpload();
  setupTextareaAutoResize();
  setupMobileToggle();
  refreshAll();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}
