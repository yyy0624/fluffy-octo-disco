/* 前端主程序：hash 路由 + 视图渲染 + 事件绑定。
 * 视图：login / identify / collection / records / detail / admin
 * 采用单一事实来源：所有数据经 PlantAPI 获取，视图只负责渲染。 */
(() => {
  'use strict';

  const API = window.PlantAPI;
  const SAFETY_TEXT = '不能仅凭本系统识别结果直接采食野生植物，野外食用存在中毒风险，需要专业人员现场确认。';

  const appEl = () => document.getElementById('app');
  const viewRoot = () => document.getElementById('view');

  function esc(s) {
    if (s === null || s === undefined) return '';
    return String(s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }

  function toast(msg, type = 'info') {
    const box = document.getElementById('toast');
    box.textContent = msg;
    box.className = `toast show ${type}`;
    clearTimeout(box._timer);
    box._timer = setTimeout(() => (box.className = 'toast'), 3200);
  }

  function requireLogin() {
    if (!API.isLoggedIn()) {
      location.hash = '#/login';
      return false;
    }
    return true;
  }

  function isAdmin() {
    const u = API.getUser();
    return u && u.role === 'admin';
  }

  // ---------- 导航 ----------
  function renderNav() {
    const nav = document.getElementById('nav');
    if (!API.isLoggedIn()) {
      nav.innerHTML = '';
      return;
    }
    const u = API.getUser();
    const links = [
      ['#/identify', '识别植物'],
      ['#/collection', '我的图鉴'],
      ['#/records', '识别记录'],
    ];
    if (isAdmin()) links.push(['#/admin', '知识库管理']);
    nav.innerHTML = `
      <span class="nav-brand">🌿 植物图鉴</span>
      <span class="nav-links">
        ${links.map(([href, text]) => `<a href="${href}">${text}</a>`).join('')}
      </span>
      <span class="nav-user">${esc(u.username)} 
        <button class="linkbtn" id="btn-logout">退出</button>
      </span>`;
    document.getElementById('btn-logout').onclick = () => {
      API.clearSession();
      location.hash = '#/login';
      renderNav();
    };
  }

  // ---------- 登录 / 注册 ----------
  function renderLogin() {
    viewRoot().innerHTML = `
      <div class="auth-wrap">
        <div class="auth-card">
          <h2>植物识别图鉴系统</h2>
          <p class="muted">面向野外食药学习 · 浏览器直接访问</p>
          <div class="tabs">
            <button class="tab active" data-tab="login">登录</button>
            <button class="tab" data-tab="register">注册</button>
          </div>
          <form id="auth-form">
            <label>用户名<input name="username" required autocomplete="username" placeholder="请输入用户名"></label>
            <label>密码<input name="password" type="password" required autocomplete="current-password" placeholder="至少 6 位"></label>
            <label id="email-label" class="hidden">邮箱（选填）<input name="email" type="email" placeholder="用于找回，可选"></label>
            <button type="submit" class="primary" id="auth-submit">登录</button>
          </form>
          <div class="safety-inline">⚠️ ${SAFETY_TEXT}</div>
        </div>
      </div>`;

    let mode = 'login';
    viewRoot().querySelectorAll('.tab').forEach((tab) => {
      tab.onclick = () => {
        mode = tab.dataset.tab;
        viewRoot().querySelectorAll('.tab').forEach((t) => t.classList.toggle('active', t === tab));
        document.getElementById('email-label').classList.toggle('hidden', mode !== 'register');
        document.getElementById('auth-submit').textContent = mode === 'login' ? '登录' : '注册';
      };
    });

    document.getElementById('auth-form').onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const payload = {
        username: fd.get('username').trim(),
        password: fd.get('password'),
      };
      if (mode === 'register' && fd.get('email')) payload.email = fd.get('email').trim();
      try {
        if (mode === 'register') {
          await API.register(payload);
          toast('注册成功，请登录', 'ok');
          // 注册后切回登录
          viewRoot().querySelector('.tab[data-tab="login"]').click();
          return;
        }
        const res = await API.login(payload);
        API.setSession(res.access_token, { username: res.username, role: res.role });
        renderNav();
        location.hash = '#/identify';
      } catch (err) {
        toast(err.message, 'err');
      }
    };
  }

  // 识别结果 · 简洁信息卡：把植物详情压成一眼能读的关键几项。
  // 数据源为后端 /api/plants/{id}（单一事实来源），字段缺失时显式标注，不编造。
  function plantBriefHtml(p) {
    const eatMap = { yes: '可食用', no: '不可食用', caution: '谨慎食用', unknown: '食用性未知' };
    const eatKey = eatMap[p.is_edible] ? p.is_edible : 'unknown';
    // 非"明确可食用"一律走黄色警示：不可食用 / 谨慎 / 未知 都不建议直接采食
    const warn = eatKey !== 'yes';
    // 有值才出块；空字段不渲染，避免出现一排空标题
    const item = (label, value, wide, cls) => value
      ? `<div class="brief-item${wide ? ' wide-2' : ''}${cls ? ' ' + cls : ''}"><span class="brief-k">${label}</span><span class="brief-v">${esc(value)}</span></div>`
      : '';
    // 如何食用：可食/谨慎食用的植物，把「适合食用方式 + 食用前处理」合并呈现，明确回答生吃还是烹饪
    const eatHow = [p.eating_methods, p.preprocess].filter(Boolean).join('；');
    const eatHowHtml = (eatKey === 'yes' || eatKey === 'caution')
      ? item('如何食用', eatHow, true, 'brief-eat-how') : '';
    const hasDetail = [p.medicinal_efficacy, p.active_compounds, p.nutrition,
      p.medicinal_parts, p.edible_parts, p.morphology,
      p.eating_methods, p.preprocess, p.usage_reference].some(Boolean);
    return `
      <div class="brief${warn ? ' brief-warn' : ''}" id="result-brief">
        <div class="brief-head">
          <h3 class="brief-name">${esc(p.chinese_name)}</h3>
          ${p.latin_name ? `<span class="brief-latin">${esc(p.latin_name)}</span>` : ''}
        </div>
        <div class="brief-badges">
          <span class="badge ${warn ? 'b-warn' : 'b-green'}">${p.family ? esc(p.family) : '科属未收录'}</span>
          ${p.is_toxic ? '<span class="badge b-danger">☠ 有毒</span>' : ''}
        </div>
        <div class="brief-grid">
          <div class="brief-item">
            <span class="brief-k">是否可食用</span>
            <span class="brief-v"><span class="brief-eat eat-${eatKey}"><span class="eat-dot"></span>${eatMap[eatKey]}</span></span>
          </div>
          ${eatHowHtml}
          ${item('利用价值', p.usage_reference, true)}
          ${item('药用价值', p.medicinal_efficacy, true)}
          ${item('活性成分', p.active_compounds, true)}
          ${item('营养成分', p.nutrition, true)}
          ${item('药用部位', p.medicinal_parts, false)}
          ${item('可食用部位', p.edible_parts, false)}
          ${item('外形特征', p.morphology, true)}
        </div>
        ${hasDetail ? '' : '<p class="hint" style="margin:12px 0 0">该物种为自动收录，详细信息尚未核实，可在图鉴详情中补充。</p>'}
        <a class="brief-more" href="#/detail/${p.id}">查看完整图鉴与我的发现记录 →</a>
      </div>`;
  }

  // ---------- 多角度图集：标准参考图 + 我的实拍，点击灯箱放大 ----------
  // 标准图路径来自详情接口 p.gallery（后端已解析为数组），经 /static/ 访问；
  // 实拍图来自发现记录关联的图片，经 /uploads/ 访问。按 URL 去重。
  function buildGallery(p, notes) {
    const seen = new Set();
    const items = [];
    const push = (url, caption, kind) => {
      if (!url || seen.has(url)) return;
      seen.add(url);
      items.push({ url, caption, kind });
    };
    if (p.cover_image) push('/static/' + p.cover_image, p.chinese_name + ' · 标准封面', '标准图');
    (p.gallery || []).forEach((path) => {
      const url = /^(https?:|\/)/.test(path) ? path : '/static/' + path;
      push(url, p.chinese_name + ' · 多角度参考图', '标准图');
    });
    (notes || []).forEach((n) => {
      if (n.image_path) push('/uploads/' + n.image_path, '我的野外实拍', '实拍');
    });
    return items;
  }

  function galleryHtml(p, items) {
    if (!items.length) return '';
    return `
      <section class="card gallery-section">
        <h3>多角度辨认图集 <span class="muted small">${items.length} 张 · 点击放大细看</span></h3>
        <div class="gallery-grid">
          ${items.map((it, i) => `
            <figure class="gallery-item" data-gidx="${i}" tabindex="0" title="点击放大">
              <img src="${esc(it.url)}" alt="${esc(it.caption)}" loading="lazy" onerror="this.style.opacity='0.25'">
              <figcaption><span class="gallery-kind${it.kind === '实拍' ? ' gk-mine' : ''}">${it.kind}</span>${esc(it.caption)}</figcaption>
            </figure>`).join('')}
        </div>
        <p class="hint" style="margin:12px 0 0">标准参考图由管理员维护，野外实拍来自你的识别记录——多角度对照有助于辨认，但仍需专业人员现场确认。</p>
      </section>`;
  }

  function openLightbox(items, index) {
    closeLightbox();
    let idx = index;
    const box = document.createElement('div');
    box.id = 'lightbox';
    box.className = 'lightbox';
    box.innerHTML = `
      <button class="lb-close" aria-label="关闭">×</button>
      <button class="lb-nav lb-prev" aria-label="上一张">‹</button>
      <figure class="lb-stage"><img class="lb-img" alt="放大查看"><figcaption class="lb-cap"></figcaption></figure>
      <button class="lb-nav lb-next" aria-label="下一张">›</button>
      <div class="lb-count"></div>`;
    document.body.appendChild(box);
    const img = box.querySelector('.lb-img');
    const cap = box.querySelector('.lb-cap');
    const count = box.querySelector('.lb-count');
    function render() {
      const it = items[idx];
      img.src = it.url;
      img.alt = it.caption;
      cap.textContent = it.caption;
      count.textContent = `${idx + 1} / ${items.length}`;
    }
    function move(d) { idx = (idx + d + items.length) % items.length; render(); }
    function onKey(e) {
      if (e.key === 'Escape') closeLightbox();
      else if (e.key === 'ArrowLeft') move(-1);
      else if (e.key === 'ArrowRight') move(1);
    }
    box.querySelector('.lb-close').onclick = closeLightbox;
    box.querySelector('.lb-prev').onclick = () => move(-1);
    box.querySelector('.lb-next').onclick = () => move(1);
    box.onclick = (e) => {
      if (e.target === box || e.target.classList.contains('lb-stage')) closeLightbox();
    };
    document.addEventListener('keydown', onKey);
    box._onkey = onKey;
    render();
  }

  function closeLightbox() {
    const box = document.getElementById('lightbox');
    if (box) {
      document.removeEventListener('keydown', box._onkey);
      box.remove();
    }
  }

  // ---------- 识别页 ----------
  function renderIdentify() {
    viewRoot().innerHTML = `
      <div class="page">
        <h2>识别植物</h2>
        <p class="muted">现场拍照或从相册上传植物照片，识别后直接显示物种的食用性、药用价值与成分。</p>
        <div class="identify-grid">
          <section class="card">
            <h3>提交照片</h3>
            <div class="camera-box">
              <video id="cam" playsinline muted class="hidden"></video>
              <canvas id="snap" class="hidden"></canvas>
              <img id="preview" alt="预览" class="hidden">
              <div id="cam-placeholder" class="cam-placeholder">📷 拍照 / 上传</div>
            </div>
            <div class="btn-row">
              <button class="primary" id="btn-camera">开启摄像头</button>
              <button class="ghost" id="btn-capture" disabled>拍照</button>
              <label class="ghost filelabel">从相册选择<input type="file" id="file-input" accept="image/*" class="hidden"></label>
            </div>
            <input type="hidden" id="pending-file-name">
            <button class="primary wide" id="btn-submit" disabled>提交识别</button>
          </section>
          <section class="card" id="result-card">
            <h3>识别结果</h3>
            <div id="result-body"><p class="muted">提交照片后在此显示识别结果与置信度。</p></div>
          </section>
        </div>
        <div class="safety-bar">⚠️ ${SAFETY_TEXT}</div>
      </div>`;

    let selectedFile = null;
    let stream = null;

    const preview = document.getElementById('preview');
    const cam = document.getElementById('cam');
    const snap = document.getElementById('snap');
    const placeholder = document.getElementById('cam-placeholder');
    const submitBtn = document.getElementById('btn-submit');
    const captureBtn = document.getElementById('btn-capture');

    function showFile(file) {
      if (!file) return;
      if (!file.type.startsWith('image/')) {
        toast('请选择图片文件', 'err');
        return;
      }
      selectedFile = file;
      preview.src = URL.createObjectURL(file);
      preview.classList.remove('hidden');
      cam.classList.add('hidden');
      placeholder.classList.add('hidden');
      submitBtn.disabled = false;
      document.getElementById('pending-file-name').value = file.name;
      stopCamera();
    }

    function stopCamera() {
      if (stream) {
        stream.getTracks().forEach((t) => t.stop());
        stream = null;
      }
      cam.classList.add('hidden');
      captureBtn.disabled = true;
    }

    document.getElementById('file-input').onchange = (e) => showFile(e.target.files[0]);

    document.getElementById('btn-camera').onclick = async () => {
      if (!navigator.mediaDevices?.getUserMedia) {
        toast('当前浏览器不支持摄像头，请改用相册上传（HTTP 环境也可能禁用摄像头）', 'err');
        return;
      }
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
        cam.srcObject = stream;
        cam.classList.remove('hidden');
        preview.classList.add('hidden');
        placeholder.classList.add('hidden');
        captureBtn.disabled = false;
        await cam.play();
      } catch (_e) {
        toast('摄像头权限被拒绝或不可用，请改用相册上传', 'err');
      }
    };

    document.getElementById('btn-capture').onclick = () => {
      if (!stream) return;
      const ctx = snap.getContext('2d');
      snap.width = cam.videoWidth || 640;
      snap.height = cam.videoHeight || 480;
      ctx.drawImage(cam, 0, 0, snap.width, snap.height);
      snap.toBlob((blob) => {
        const file = new File([blob], `camera_${Date.now()}.jpg`, { type: 'image/jpeg' });
        showFile(file);
      }, 'image/jpeg');
    };

    submitBtn.onclick = async () => {
      if (!selectedFile) { toast('请先选择或拍摄照片', 'err'); return; }
      submitBtn.disabled = true;
      submitBtn.textContent = '识别中…';
      const body = document.getElementById('result-body');
      const resultCard = document.getElementById('result-card');
      resultCard.classList.remove('result-card-warn');
      body.innerHTML = '<p class="muted">正在提交并识别，请稍候…</p>';
      try {
        const res = await API.identify(selectedFile);
        const conf = res.raw_confidence == null ? '—' : `${(res.raw_confidence * 100).toFixed(1)}%`;
        let html = `
          <div class="${res.need_correction ? 'result-warn' : 'result-ok'}">
            <h3>${res.need_correction ? '⚠️ 识别把握较低' : '✅ 识别成功'}</h3>
            <table class="kv">
              <tr><th>识别结果</th><td>${esc(res.raw_species || '未识别到物种')}</td></tr>
              <tr><th>置信度</th><td>${conf}</td></tr>
              <tr><th>图鉴状态</th><td>${res.just_unlocked ? '🎉 首次解锁' : (res.need_correction ? '待你确认' : '已解锁过，新增记录')}</td></tr>
            </table>
            <img class="result-img" src="${esc(res.image_url)}" alt="本次实拍">
            ${res.risk_message ? `<p class="warn-text">⚠️ ${esc(res.risk_message)}</p>` : ''}`;
        // 低置信度：候选物种选择区（用户自己决定是否加入图鉴）
        if (res.need_correction && res.candidates && res.candidates.length) {
          const opts = res.candidates.map((c) =>
            `<option value="${c.id}" ${c.id === res.suggest_plant_id ? 'selected' : ''}>${esc(c.chinese_name)}${c.family ? '（' + esc(c.family) + '）' : ''}</option>`
          ).join('');
          html += `
            <div class="choose-box">
              <p class="choose-tip">系统把握不足，请自行核对照片与下方物种特征，确认后再加入图鉴——<b>误认有毒植物有中毒风险</b>。</p>
              <label>选择物种：<select id="candidate-select" class="candidate-select">${opts}</select></label>
              <a class="linkbtn" id="preview-candidate" href="javascript:void(0)">先看该物种详情</a>
              <div class="btn-row">
                <button class="primary" id="confirm-add">确认加入图鉴</button>
                <button class="ghost" id="skip-add">暂不加入</button>
              </div>
            </div>`;
        } else if (res.need_correction) {
          html += '<p class="warn-text">本次未能识别到植物，请在光线充足下拍全花、叶、茎特征后重新拍摄。</p>';
        } else {
          html += '<p class="hint">下方为你整理了该植物的关键信息，点「查看完整图鉴」可补充野外发现记录。</p>';
        }
        html += '</div>';
        body.innerHTML = html;

        // 绑定低置信度选择交互
        if (res.need_correction && res.candidates && res.candidates.length) {
          const sel = document.getElementById('candidate-select');
          document.getElementById('preview-candidate').onclick = () => {
            const c = res.candidates.find((x) => x.id === Number(sel.value));
            if (c) window.open(`#/detail/${c.id}`, '_blank');
          };
          document.getElementById('skip-add').onclick = () => {
            toast('已跳过，本次识别仍保存在「识别记录」中');
            document.querySelector('.choose-box').innerHTML =
              '<p class="hint">已跳过加入图鉴。你仍可在「识别记录」里查看本次结果，或重新拍摄识别。</p>';
          };
          document.getElementById('confirm-add').onclick = async (ev) => {
            const btn = ev.currentTarget;
            btn.disabled = true; btn.textContent = '加入中…';
            try {
              const out = await API.correct(res.record_id, Number(sel.value));
              toast(out.message, 'ok');
              // 重新渲染结果区为已确认状态
              const plant = await API.plant(out.plant_id);
              body.innerHTML = `
                <div class="result-ok">
                  <h3>✅ 已确认并加入图鉴</h3>
                  <table class="kv">
                    <tr><th>物种</th><td>${esc(out.final_species)}</td></tr>
                    <tr><th>图鉴状态</th><td>${out.just_unlocked ? '🎉 首次解锁' : '此前已解锁'}</td></tr>
                  </table>
                  <img class="result-img" src="${esc(res.image_url)}" alt="本次实拍">
                </div>` + plantBriefHtml(plant);
            } catch (err) {
              toast(err.message, 'err');
              btn.disabled = false; btn.textContent = '确认加入图鉴';
            }
          };
        }
        // 识别成功且已关联图鉴：拉取详情渲染简洁信息卡（失败只降级卡片，不动识别结果）
        if (res.plant_id) {
          try {
            const plant = await API.plant(res.plant_id);
            // 非明确可食用：整张结果卡切换黄色警示基调
            if (plant.is_edible !== 'yes') resultCard.classList.add('result-card-warn');
            body.insertAdjacentHTML('beforeend', plantBriefHtml(plant));
          } catch (_e) {
            body.insertAdjacentHTML('beforeend',
              '<p class="hint" style="margin-top:12px">图鉴详情加载失败，可稍后到「我的图鉴」查看该植物。</p>');
          }
        }
      } catch (err) {
        body.innerHTML = `<p class="err-text">识别失败：${esc(err.message)}</p>`;
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = '提交识别';
      }
    };
  }

  // ---------- 识别记录（历史列表） ----------
  function renderRecords() {
    viewRoot().innerHTML = `
      <div class="page">
        <a class="back" href="#/identify">← 返回识别</a>
        <h2>识别记录</h2>
        <p class="muted">这里保存你每一次识别的照片与结果。低置信度未确认的物种可在此重新确认加入图鉴。</p>
        <div id="records-body"><p class="muted">正在加载识别记录…</p></div>
      </div>`;
    const body = document.getElementById('records-body');
    API.records().then((records) => {
      if (!records.length) {
        body.innerHTML = '<p class="hint">还没有识别记录。去「识别植物」上传一张照片吧。</p>';
        return;
      }
      const statusMap = { success: '已确认', uncertain: '待确认', failed: '未识别' };
      body.innerHTML = `
        <div class="records-grid">
          ${records.map((r) => {
            const conf = r.raw_confidence == null ? '—' : `${(r.raw_confidence * 100).toFixed(1)}%`;
            const name = r.final_species || r.raw_species || '未识别到物种';
            const badgeCls = r.status === 'success' ? 'b-green' : (r.status === 'uncertain' ? 'b-warn' : 'b-gray');
            return `
              <article class="card record-card" data-rid="${r.id}">
                <img class="record-img" src="${esc(r.image_url || '')}" alt="识别实拍 · 点击放大" loading="lazy" title="点击放大">
                <div class="record-meta">
                  <div class="record-head">
                    <b>${esc(name)}</b>
                    <span class="badge ${badgeCls}">${statusMap[r.status] || esc(r.status)}</span>
                  </div>
                  <p class="muted small">置信度 ${conf} · ${esc(new Date(r.created_at).toLocaleString('zh-CN'))}</p>
                  ${r.was_corrected ? '<p class="muted small">✓ 经你手动校正</p>' : ''}
                  <div class="btn-row">
                    ${r.plant_id ? `<a class="ghost" href="#/detail/${r.plant_id}">查看图鉴详情</a>` : ''}
                    ${r.status === 'uncertain' ? `<button class="primary reselect" data-rid="${r.id}">确认物种</button>` : ''}
                    <button class="linkbtn danger record-del" data-del="${r.id}">删除记录</button>
                  </div>
                </div>
              </article>`;
          }).join('')}
        </div>`;
      // 实拍图点击放大；加载失败给出可见提示（常见于图片文件被清理）
      body.querySelectorAll('.record-img').forEach((img) => {
        img.onerror = () => img.classList.add('img-broken');
        img.onclick = () => {
          if (!img.getAttribute('src')) return;
          openLightbox([{ url: img.src, caption: '当时的识别实拍', kind: '实拍' }], 0);
        };
      });
      // 待确认记录：重新选择物种加入图鉴
      body.querySelectorAll('.reselect').forEach((btn) => {
        btn.onclick = () => openReselect(Number(btn.dataset.rid), records);
      });
      // 手动删除单条识别记录
      body.querySelectorAll('.record-del').forEach((btn) => {
        btn.onclick = async (e) => {
          e.stopPropagation();
          if (!confirm('确定删除这条识别记录吗？当时的照片和关联笔记会一并删除，无法恢复。')) return;
          btn.disabled = true; btn.textContent = '删除中…';
          try {
            const out = await API.deleteRecord(Number(btn.dataset.del));
            toast(out.message || '已删除', 'ok');
            renderRecords();
          } catch (err) {
            toast(err.message, 'err');
            btn.disabled = false; btn.textContent = '删除记录';
          }
        };
      });
    }).catch((err) => {
      body.innerHTML = `<p class="err-text">加载失败：${esc(err.message)}</p>`;
    });
  }

  // 在记录页对"待确认"记录重新选择物种（复用 correct 接口）
  async function openReselect(recordId, records) {
    const rec = records.find((r) => r.id === recordId);
    if (!rec) return;
    try {
      const plants = await API.plants();
      const opts = plants.map((p) =>
        `<option value="${p.id}">${esc(p.chinese_name)}${p.family ? '（' + esc(p.family) + '）' : ''}</option>`
      ).join('');
      const box = document.createElement('div');
      box.className = 'reselect-box';
      box.innerHTML = `
        <p>为这次识别（原判 <b>${esc(rec.raw_species || '未识别')}</b>，置信度 ${rec.raw_confidence == null ? '—' : (rec.raw_confidence * 100).toFixed(1) + '%'}）选择正确物种：</p>
        <select class="candidate-select" id="reselect-sel">${opts}</select>
        <div class="btn-row"><button class="primary" id="reselect-ok">确认加入图鉴</button><button class="ghost" id="reselect-cancel">取消</button></div>`;
      const card = document.querySelector(`[data-rid="${recordId}"]`);
      if (card) card.appendChild(box);
      document.getElementById('reselect-cancel').onclick = () => box.remove();
      document.getElementById('reselect-ok').onclick = async (ev) => {
        const b = ev.currentTarget; b.disabled = true; b.textContent = '加入中…';
        try {
          const out = await API.correct(recordId, Number(document.getElementById('reselect-sel').value));
          toast(out.message, 'ok');
          renderRecords();
        } catch (err) { toast(err.message, 'err'); b.disabled = false; b.textContent = '确认加入图鉴'; }
      };
    } catch (err) { toast(err.message, 'err'); }
  }

  // ---------- 我的图鉴（列表 + 多条件筛选） ----------
  function renderCollection() {
    viewRoot().innerHTML = `
      <div class="page">
        <h2>我的图鉴集</h2>
        <div class="filters">
          <select id="f-edible">
            <option value="">全部·可食用</option>
            <option value="yes">可食用</option>
            <option value="no">不可食用</option>
            <option value="caution">谨慎食用</option>
            <option value="unknown">未知</option>
          </select>
          <select id="f-toxic">
            <option value="">全部·毒性</option>
            <option value="true">有毒</option>
            <option value="false">无毒</option>
          </select>
          <input id="f-family" placeholder="按科筛选，如 菊科">
          <input id="f-place" placeholder="按采集地点筛选">
          <select id="f-sort">
            <option value="unlock_time">按解锁时间</option>
            <option value="chinese_name">按中文名</option>
          </select>
          <button class="primary" id="btn-filter">筛选</button>
          <span class="view-toggle">
            <button class="ghost active" id="mode-card">卡片</button>
            <button class="ghost" id="mode-list">列表</button>
          </span>
        </div>
        <div id="collection-body"><p class="muted">加载中…</p></div>
        <div class="safety-bar">⚠️ ${SAFETY_TEXT}</div>
      </div>`;

    let mode = 'card';
    const body = document.getElementById('collection-body');

    async function load() {
      const params = {
        sort_by: document.getElementById('f-sort').value,
      };
      const edible = document.getElementById('f-edible').value;
      const toxic = document.getElementById('f-toxic').value;
      const family = document.getElementById('f-family').value.trim();
      const place = document.getElementById('f-place').value.trim();
      if (edible) params.is_edible = edible;
      if (toxic) params.is_toxic = toxic;
      if (family) params.family = family;
      if (place) params.place = place;

      try {
        const items = await API.collection(params);
        if (!items.length) {
          body.innerHTML = '<div class="empty">暂无已解锁植物，去识别一株吧 🌱</div>';
          return;
        }
        if (mode === 'card') {
          body.innerHTML = `<div class="card-grid">${items.map((it) => cardHtml(it)).join('')}</div>`;
        } else {
          body.innerHTML = `<div class="list">${items.map((it) => listHtml(it)).join('')}</div>`;
        }
        body.querySelectorAll('[data-plant]').forEach((el) => {
          el.onclick = () => (location.hash = `#/detail/${el.dataset.plant}`);
        });
        // 从「我的图鉴」移除：只删当前用户的解锁，不动知识库，不动识别记录
        body.querySelectorAll('.unlock-del').forEach((btn) => {
          btn.onclick = async (e) => {
            e.preventDefault(); e.stopPropagation();
            if (!confirm('确定从「我的图鉴」移除这个植物吗？\n\n只移除你的收藏，不会删除知识库物种；你为它写的发现笔记也会一并删除。识别记录仍保留，可在「识别记录」中单独删除。')) return;
            btn.disabled = true; btn.textContent = '移除中…';
            try {
              const out = await API.deleteCollection(Number(btn.dataset.unlock));
              toast(out.message || '已移除', 'ok');
              load();
            } catch (err) {
              toast(err.message, 'err');
              btn.disabled = false; btn.textContent = '从图鉴移除';
            }
          };
        });
      } catch (err) {
        body.innerHTML = `<p class="err-text">加载失败：${esc(err.message)}</p>`;
      }
    }

    function badges(p) {
      const edibleMap = { yes: '可食用', no: '不可食用', caution: '谨慎食用', unknown: '食用性未知' };
      return `
        <span class="badge ${p.is_edible === 'yes' ? 'b-green' : (p.is_edible === 'no' ? 'b-red' : 'b-gray')}">${edibleMap[p.is_edible] || '未知'}</span>
        ${p.is_toxic ? '<span class="badge b-danger">☠ 有毒</span>' : ''}`;
    }

    function cardHtml(it) {
      const p = it.plant;
      const img = p.cover_image
        ? `/static/${esc(p.cover_image)}`
        : '/static/assets/leaf-placeholder.svg';
      return `
        <div class="plant-card" data-plant="${p.id}" tabindex="0">
          <div class="plant-thumb"><img src="${img}" alt="${esc(p.chinese_name)}" onerror="this.src='/static/assets/leaf-placeholder.svg'"></div>
          <div class="plant-info">
            <h4>${esc(p.chinese_name)}</h4>
            <p class="latin">${esc(p.latin_name || '')}</p>
            <div>${badges(p)}</div>
            <p class="muted small">解锁于 ${new Date(it.first_seen_at).toLocaleDateString('zh-CN')} · ${it.note_count} 条发现记录</p>
            <button class="linkbtn danger unlock-del" data-unlock="${p.id}" title="只移除你的收藏，不删除知识库物种">从图鉴移除</button>
          </div>
        </div>`;
    }

    function listHtml(it) {
      const p = it.plant;
      return `
        <div class="plant-row" data-plant="${p.id}" tabindex="0">
          <span class="row-name">${esc(p.chinese_name)}</span>
          <span class="latin">${esc(p.latin_name || '')}</span>
          <span>${badges(p)}</span>
          <span class="muted small">${esc(p.family || '')}</span>
          <span class="muted small">${new Date(it.first_seen_at).toLocaleDateString('zh-CN')}</span>
          <span><button class="linkbtn danger unlock-del" data-unlock="${p.id}" title="只移除你的收藏，不删除知识库物种">从图鉴移除</button></span>
        </div>`;
    }

    document.getElementById('btn-filter').onclick = load;
    document.getElementById('mode-card').onclick = () => {
      mode = 'card';
      document.getElementById('mode-card').classList.add('active');
      document.getElementById('mode-list').classList.remove('active');
      load();
    };
    document.getElementById('mode-list').onclick = () => {
      mode = 'list';
      document.getElementById('mode-list').classList.add('active');
      document.getElementById('mode-card').classList.remove('active');
      load();
    };
    load();
  }

  // ---------- 详情页：标准科普 + 核心学习 + 个人发现记录 ----------
  async function renderDetail(plantId) {
    viewRoot().innerHTML = '<div class="page"><p class="muted">加载详情…</p></div>';
    try {
      const [p, notes] = await Promise.all([
        API.plant(plantId),
        API.discoveries(plantId),
      ]);
      const section = (title, rows) => rows.length
        ? `<section class="card"><h3>${title}</h3>${rows.map(([k, v]) => v ? `<p><b>${k}：</b>${esc(v)}</p>` : '').join('')}</section>`
        : '';
      const galleryItems = buildGallery(p, notes);
      viewRoot().innerHTML = `
        <div class="page">
          <a class="back" href="#/collection">← 返回图鉴</a>
          <h2>${esc(p.chinese_name)} <small class="latin">${esc(p.latin_name || '')}</small></h2>
          <div>${p.is_toxic ? '<span class="badge b-danger">☠ 有毒植物</span>' : ''}
               <span class="badge b-gray">${esc(p.family || '')} ${esc(p.genus || '')}</span></div>
          ${galleryHtml(p, galleryItems)}
          <div class="detail-grid">
            ${section('科普基础信息', [
              ['中文名', p.chinese_name], ['拉丁学名', p.latin_name],
              ['科属', [p.family, p.genus].filter(Boolean).join(' / ')],
              ['外形特征', p.morphology], ['生长环境', p.habitat],
              ['野外分布', p.distribution], ['花期果期', p.flowering_fruit],
            ])}
            ${section('药理相关', [
              ['传统药用功效', p.medicinal_efficacy], ['现代活性成分', p.active_compounds],
              ['药用部位', p.medicinal_parts], ['用法参考', p.usage_reference],
              ['禁忌', p.contraindications], ['毒性与误食风险', p.toxicity_risk],
            ])}
            ${section('营养相关', [
              ['可食用部位', p.edible_parts], ['营养成分', p.nutrition],
              ['风味特点', p.flavor], ['适合食用方式', p.eating_methods],
            ])}
            ${section('野外生存指引', [
              ['是否可食用', { yes: '可食用', no: '不可食用', caution: '谨慎食用', unknown: '未知' }[p.is_edible]],
              ['食用前处理', p.preprocess], ['易混淆有毒相似种', p.confused_species],
              ['绝对不能采食警示', p.warning],
            ])}
          </div>
          <div class="safety-bar strong">⚠️ ${SAFETY_TEXT}</div>
          <section class="card">
            <h3>我的野外发现记录</h3>
            <div id="notes-list"></div>
            <button class="primary" id="btn-add-note">+ 新增发现记录</button>
            <div id="note-form-box"></div>
          </section>
        </div>`;
      renderNotes(notes, p.id);
      // 图集点击放大：支持鼠标、键盘回车，灯箱内左右键切换 / ESC 关闭
      viewRoot().querySelectorAll('[data-gidx]').forEach((el) => {
        const open = () => openLightbox(galleryItems, Number(el.dataset.gidx));
        el.onclick = open;
        el.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } };
      });
    } catch (err) {
      viewRoot().innerHTML = `<div class="page"><p class="err-text">加载失败：${esc(err.message)}</p></div>`;
    }
  }

  function renderNotes(notes, plantId) {
    const list = document.getElementById('notes-list');
    if (!notes.length) {
      list.innerHTML = '<p class="muted">还没有发现记录。点击下方按钮添加你的观察笔记与照片。</p>';
    } else {
      list.innerHTML = notes.map((n) => {
        const loc = n.location_granted && n.latitude && n.longitude
          ? `位置：${n.latitude}, ${n.longitude} ${n.place_name ? '（' + esc(n.place_name) + '）' : ''}`
          : '位置：未提供（未授权）';
        return `
          <div class="note-item">
            <div class="note-meta">${new Date(n.created_at).toLocaleString('zh-CN')} · ${loc}</div>
            ${n.image_path ? `<img class="note-img" src="/uploads/${esc(n.image_path)}" alt="实拍" onerror="this.style.display='none'">` : ''}
            <p>${esc(n.note || '（无笔记）')}</p>
            <div class="btn-row">
              <button class="linkbtn" data-edit="${n.id}">编辑</button>
              <button class="linkbtn danger" data-del="${n.id}">删除</button>
            </div>
          </div>`;
      }).join('');
      list.querySelectorAll('[data-edit]').forEach((btn) => {
        btn.onclick = () => openNoteForm(notes.find((n) => n.id === Number(btn.dataset.edit)), plantId);
      });
      list.querySelectorAll('[data-del]').forEach((btn) => {
        btn.onclick = async () => {
          if (!confirm('确定删除这条发现记录吗？')) return;
          try {
            await API.deleteNote(Number(btn.dataset.del));
            toast('已删除', 'ok');
            renderDetail(plantId);
          } catch (err) { toast(err.message, 'err'); }
        };
      });
    }

    document.getElementById('btn-add-note').onclick = () => openNoteForm(null, plantId);
  }

  // 新增/编辑发现记录：需要 record_id，从该用户的识别记录中取最近一条匹配该植物的
  async function openNoteForm(note, plantId) {
    const box = document.getElementById('note-form-box');
    let recordId = note ? note.record_id : null;
    if (!recordId) {
      try {
        const records = await API.records();
        const match = records.find((r) => r.plant_id === Number(plantId));
        if (!match) {
          toast('该植物还没有关联的识别记录，请先成功识别后再添加发现记录', 'err');
          return;
        }
        recordId = match.id;
      } catch (err) { toast(err.message, 'err'); return; }
    }

    box.innerHTML = `
      <form class="note-form" id="note-form">
        <h4>${note ? '编辑' : '新增'}发现记录</h4>
        <label><input type="checkbox" name="grant" ${note && note.location_granted ? 'checked' : ''}> 授权采集地理位置（可拒绝，不影响识别与解锁）</label>
        <div class="geo-row">
          <label>纬度<input name="lat" type="number" step="0.0000001" min="-90" max="90" value="${note && note.latitude ? note.latitude : ''}"></label>
          <label>经度<input name="lon" type="number" step="0.0000001" min="-180" max="180" value="${note && note.longitude ? note.longitude : ''}"></label>
          <label>地点名称<input name="place" value="${esc(note ? (note.place_name || '') : '')}"></label>
        </div>
        <button type="button" class="ghost" id="btn-geo">获取当前位置</button>
        <label>观察笔记 / 采食体验 / 采集提醒<textarea name="content" rows="4" maxlength="5000">${esc(note ? (note.note || '') : '')}</textarea></label>
        <div class="safety-inline">⚠️ ${SAFETY_TEXT}</div>
        <div class="btn-row">
          <button type="submit" class="primary">保存</button>
          <button type="button" class="ghost" id="btn-cancel-note">取消</button>
        </div>
      </form>`;

    const form = document.getElementById('note-form');
    const grant = form.elements.grant;
    document.getElementById('btn-geo').onclick = () => {
      if (!grant.checked) { toast('请先勾选授权采集位置', 'err'); return; }
      if (!navigator.geolocation) { toast('浏览器不支持定位', 'err'); return; }
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          form.elements.lat.value = pos.coords.latitude.toFixed(7);
          form.elements.lon.value = pos.coords.longitude.toFixed(7);
          toast('已获取位置', 'ok');
        },
        () => toast('定位失败或被拒绝，可手动填写或留空', 'err'),
        { timeout: 8000 }
      );
    };
    document.getElementById('btn-cancel-note').onclick = () => (box.innerHTML = '');

    form.onsubmit = async (e) => {
      e.preventDefault();
      const payload = {
        record_id: recordId,
        location_granted: grant.checked,
        note: form.elements.content.value,
      };
      if (grant.checked) {
        const lat = form.elements.lat.value;
        const lon = form.elements.lon.value;
        if (lat) payload.latitude = Number(lat);
        if (lon) payload.longitude = Number(lon);
        if (form.elements.place.value) payload.place_name = form.elements.place.value;
      }
      try {
        if (note) await API.updateNote(note.id, payload);
        else await API.addNote(payload);
        toast('已保存', 'ok');
        renderDetail(plantId);
      } catch (err) { toast(err.message, 'err'); }
    };
  }

  // ---------- 管理后台 ----------
  function renderAdmin() {
    if (!isAdmin()) { toast('需要管理员权限', 'err'); location.hash = '#/collection'; return; }
    viewRoot().innerHTML = `
      <div class="page">
        <h2>知识库管理</h2>
        <p class="muted">管理员校对、补充药理/营养/野外采食风险数据，重点标注有毒与易误认品种。</p>
        <div id="admin-stats" class="stats"></div>
        <button class="primary" id="btn-new-plant">+ 新增植物</button>
        <div id="admin-form-box"></div>
        <div id="admin-plant-list"><p class="muted">加载中…</p></div>
      </div>`;
    loadStats();
    loadPlantList();
    document.getElementById('btn-new-plant').onclick = () => openPlantForm(null);
  }

  async function loadStats() {
    try {
      const s = await API.adminStats();
      document.getElementById('admin-stats').innerHTML = `
        <div class="stat"><b>${s.total}</b><span>物种总数</span></div>
        <div class="stat"><b>${s.edible}</b><span>可食用</span></div>
        <div class="stat danger"><b>${s.toxic}</b><span>有毒</span></div>
        <div class="stat"><b>${s.draft}</b><span>草稿</span></div>`;
    } catch (err) { toast(err.message, 'err'); }
  }

  async function loadPlantList() {
    const box = document.getElementById('admin-plant-list');
    try {
      const plants = await API.plants('');
      box.innerHTML = `<div class="list">${plants.map((p) => `
        <div class="plant-row">
          <span class="row-name">${esc(p.chinese_name)} ${p.is_toxic ? '<span class="badge b-danger">☠ 有毒</span>' : ''}</span>
          <span class="latin">${esc(p.latin_name || '')}</span>
          <span class="muted small">${esc(p.family || '')}</span>
          <span class="btn-row">
            <button class="linkbtn" data-edit="${p.id}">编辑</button>
            <button class="linkbtn danger" data-del="${p.id}">删除</button>
          </span>
        </div>`).join('')}</div>`;
      box.querySelectorAll('[data-edit]').forEach((btn) => {
        btn.onclick = () => openPlantForm(plants.find((p) => p.id === Number(btn.dataset.edit)));
      });
      box.querySelectorAll('[data-del]').forEach((btn) => {
        btn.onclick = async () => {
          if (!confirm('确定删除该物种？相关图鉴与记录中的引用会被清除。')) return;
          try {
            await API.adminDeletePlant(Number(btn.dataset.del));
            toast('已删除', 'ok');
            loadStats(); loadPlantList();
          } catch (err) { toast(err.message, 'err'); }
        };
      });
    } catch (err) { box.innerHTML = `<p class="err-text">${esc(err.message)}</p>`; }
  }

  const PLANT_FIELDS = [
    ['chinese_name', '中文名'], ['latin_name', '拉丁学名'], ['family', '科'], ['genus', '属'],
    ['morphology', '外形特征', 'textarea'], ['habitat', '生长环境', 'textarea'],
    ['distribution', '野外分布', 'textarea'], ['flowering_fruit', '花期果期'],
    ['medicinal_efficacy', '传统药用功效', 'textarea'], ['active_compounds', '现代活性成分', 'textarea'],
    ['medicinal_parts', '药用部位'], ['usage_reference', '用法参考', 'textarea'],
    ['contraindications', '禁忌', 'textarea'], ['toxicity_risk', '毒性与误食风险', 'textarea'],
    ['edible_parts', '可食用部位'], ['nutrition', '营养成分', 'textarea'],
    ['flavor', '风味特点'], ['eating_methods', '适合食用方式', 'textarea'],
    ['preprocess', '食用前处理（焯水/去毒/蒸煮）', 'textarea'],
    ['confused_species', '易混淆有毒相似种对比', 'textarea'],
    ['warning', '绝对不能采食警示', 'textarea'], ['cover_image', '封面图相对路径'],
    ['gallery_images', '多角度图集（每行一个图片路径）', 'gallery'],
  ];

  // 图集：后端存 JSON 数组字符串；表单用每行一条路径，提交时统一转成 JSON
  function galleryPaths(value) {
    if (!value) return [];
    if (Array.isArray(value)) return value.map(String).filter(Boolean);
    try {
      const parsed = JSON.parse(value);
      if (Array.isArray(parsed)) return parsed.map(String).filter(Boolean);
    } catch (_e) { /* 非 JSON：按行解析 */ }
    return String(value).split(/[\n,，]+/).map((s) => s.trim()).filter(Boolean);
  }

  async function openPlantForm(plant) {
    const box = document.getElementById('admin-form-box');
    const fieldHtml = PLANT_FIELDS.map(([key, label, type]) => {
      // gallery_images 后端返回 JSON 字符串，展示时转成每行一条路径
      const val = key === 'gallery_images'
        ? esc(galleryPaths(plant ? plant.gallery_images : '').join('\n'))
        : (plant ? esc(plant[key] || '') : '');
      if (type === 'gallery') {
        return `<label class="field-full">${label}<textarea name="${key}" rows="3" placeholder="assets/gallery/xxx-bloom.svg&#10;assets/gallery/xxx-leaf.svg">${val}</textarea></label>`;
      }
      return type === 'textarea'
        ? `<label>${label}<textarea name="${key}" rows="2">${val}</textarea></label>`
        : `<label>${label}<input name="${key}" value="${val}"></label>`;
    }).join('');
    box.innerHTML = `
      <form class="admin-form card" id="plant-form">
        <h3>${plant ? '编辑' : '新增'}植物</h3>
        <div class="form-grid">
          ${fieldHtml}
          <label>是否可食用
            <select name="is_edible">
              ${['unknown', 'yes', 'no', 'caution'].map((v) => `<option value="${v}" ${plant && plant.is_edible === v ? 'selected' : ''}>${{unknown:'未知',yes:'可食用',no:'不可食用',caution:'谨慎食用'}[v]}</option>`).join('')}
            </select>
          </label>
          <label class="checkbox-label"><input type="checkbox" name="is_toxic" ${plant && plant.is_toxic ? 'checked' : ''}> 有毒植物</label>
          <label>状态
            <select name="review_status">
              <option value="published" ${!plant || plant.review_status === 'published' ? 'selected' : ''}>发布</option>
              <option value="draft" ${plant && plant.review_status === 'draft' ? 'selected' : ''}>草稿</option>
            </select>
          </label>
        </div>
        <div class="safety-inline">⚠️ ${SAFETY_TEXT}</div>
        <div class="btn-row">
          <button type="submit" class="primary">保存</button>
          <button type="button" class="ghost" id="btn-cancel-plant">取消</button>
        </div>
      </form>`;
    document.getElementById('btn-cancel-plant').onclick = () => (box.innerHTML = '');
    document.getElementById('plant-form').onsubmit = async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const payload = {};
      PLANT_FIELDS.forEach(([key]) => { payload[key] = fd.get(key) || ''; });
      // 多行路径 → JSON 数组字符串（空则存 "[]"，避免 JSON 解析歧义）
      payload.gallery_images = JSON.stringify(galleryPaths(payload.gallery_images));
      payload.is_edible = fd.get('is_edible');
      payload.is_toxic = fd.get('is_toxic') === 'on';
      payload.review_status = fd.get('review_status');
      if (!payload.chinese_name) { toast('中文名必填', 'err'); return; }
      try {
        if (plant) await API.adminUpdatePlant(plant.id, payload);
        else await API.adminCreatePlant(payload);
        toast('已保存', 'ok');
        box.innerHTML = '';
        loadStats(); loadPlantList();
      } catch (err) { toast(err.message, 'err'); }
    };
  }

  // ---------- 路由分发 ----------
  function route() {
    renderNav();
    const hash = location.hash || '#/login';
    if (!API.isLoggedIn() && hash !== '#/login') {
      location.hash = '#/login';
      return;
    }
    if (hash === '#/login') { renderLogin(); return; }
    if (hash.startsWith('#/detail/')) {
      renderDetail(Number(hash.split('/')[2]));
      return;
    }
    switch (hash) {
      case '#/identify': renderIdentify(); break;
      case '#/collection': renderCollection(); break;
      case '#/records': renderRecords(); break;
      case '#/admin': renderAdmin(); break;
      default:
        location.hash = API.isLoggedIn() ? '#/identify' : '#/login';
    }
  }

  window.addEventListener('hashchange', route);
  document.addEventListener('DOMContentLoaded', () => {
    if (!location.hash) location.hash = API.isLoggedIn() ? '#/identify' : '#/login';
    route();
  });
})();
