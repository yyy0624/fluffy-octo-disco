/* API 封装：统一处理 JWT、错误、基础地址。
 * 零构建，浏览器原生 ES Module；不使用全局污染。 */
(() => {
  'use strict';

  const TOKEN_KEY = 'plantatlas_token';
  const USER_KEY = 'plantatlas_user';

  function getToken() {
    return localStorage.getItem(TOKEN_KEY) || '';
  }

  function getUser() {
    try {
      return JSON.parse(localStorage.getItem(USER_KEY) || 'null');
    } catch (_e) {
      return null;
    }
  }

  function setSession(token, user) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  }

  function clearSession() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  }

  // 统一请求：自动带 Bearer；JSON 解析；非 2xx 抛出带 detail 的错误
  async function request(path, { method = 'GET', body, form } = {}) {
    const headers = {};
    const token = getToken();
    if (token) headers['Authorization'] = `Bearer ${token}`;

    let payload = body;
    if (body && !form) {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(body);
    }

    let resp;
    try {
      resp = await fetch(path, { method, headers, body: form || payload });
    } catch (_e) {
      throw new Error('无法连接到服务器，请检查后端是否已启动');
    }

    const isJson = (resp.headers.get('content-type') || '').includes('application/json');
    const data = isJson ? await resp.json() : null;
    if (!resp.ok) {
      if (resp.status === 401) {
        clearSession();
        // 让外层视图自行处理跳转，避免强制刷新打断体验
      }
      const msg = data && (data.detail?.msg || data.detail)
        ? (typeof data.detail === 'string' ? data.detail : '输入校验未通过')
        : `请求失败（${resp.status}）`;
      const err = new Error(msg);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  // 暴露到受限命名空间，供各视图模块调用
  window.PlantAPI = {
    getToken,
    getUser,
    setSession,
    clearSession,
    request,
    isLoggedIn: () => Boolean(getToken()),

    register: (data) => request('/api/auth/register', { method: 'POST', body: data }),
    login: (data) => request('/api/auth/login', { method: 'POST', body: data }),

    identify: (file) => {
      const form = new FormData();
      form.append('file', file);
      return request('/api/identify', { method: 'POST', form });
    },
    correct: (recordId, plantId) =>
      request('/api/identify/correct', {
        method: 'POST', body: { record_id: recordId, plant_id: plantId },
      }),

    collection: (params = {}) => {
      const q = new URLSearchParams(params).toString();
      return request(`/api/collection${q ? '?' + q : ''}`);
    },
    plants: (keyword = '') =>
      request(`/api/plants${keyword ? '?keyword=' + encodeURIComponent(keyword) : ''}`),
    plant: (id) => request(`/api/plants/${id}`),
    records: () => request('/api/records'),
    deleteRecord: (id) => request(`/api/records/${id}`, { method: 'DELETE' }),
    deleteCollection: (plantId) => request(`/api/collection/${plantId}`, { method: 'DELETE' }),
    discoveries: (plantId) =>
      request(`/api/discoveries${plantId ? '?plant_id=' + plantId : ''}`),

    addNote: (data) => request('/api/discoveries', { method: 'POST', body: data }),
    updateNote: (id, data) => request(`/api/discoveries/${id}`, { method: 'PUT', body: data }),
    deleteNote: (id) => request(`/api/discoveries/${id}`, { method: 'DELETE' }),

    adminStats: () => request('/api/admin/stats'),
    adminCreatePlant: (data) => request('/api/admin/plants', { method: 'POST', body: data }),
    adminUpdatePlant: (id, data) =>
      request(`/api/admin/plants/${id}`, { method: 'PUT', body: data }),
    adminDeletePlant: (id) =>
      request(`/api/admin/plants/${id}`, { method: 'DELETE' }),
  };
})();
