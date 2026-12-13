/* auth-gate.js v1 - 統一前端登入閘（不含任何 logo） */
(function () {
  "use strict";
  var KEY = "auth-gate:v1";
  var H = "38b88634e3bf6930eb97535799530542456865c31dab87044d1870c25c43ded0";
  // 同網域 iframe 內嵌時由上層頁面負責保護
  try { if (window.top !== window && window.top.location.origin === window.location.origin) return; } catch (e) {}
  try { if (window.localStorage.getItem(KEY) === H) return; } catch (e) {}

  function sha256(ascii) {
    function rr(v, a) { return (v >>> a) | (v << (32 - a)); }
    var bytes = unescape(encodeURIComponent(ascii)), i, j, words = [], res = "";
    var bl = bytes.length * 8, hash = [], k = [], pc = 0, isC = {};
    for (var c = 2; pc < 64; c++) {
      if (!isC[c]) {
        for (i = 0; i < 313; i += c) isC[i] = c;
        hash[pc] = (Math.pow(c, .5) * 4294967296) | 0;
        k[pc++] = (Math.pow(c, 1 / 3) * 4294967296) | 0;
      }
    }
    hash = hash.slice(0, 8);
    bytes += "\x80";
    while (bytes.length % 64 - 56) bytes += "\x00";
    for (i = 0; i < bytes.length; i++) {
      j = bytes.charCodeAt(i);
      words[i >> 2] |= j << ((3 - i) % 4) * 8;
    }
    words[words.length] = ((bl / 4294967296) | 0);
    words[words.length] = (bl | 0);
    for (j = 0; j < words.length;) {
      var w = words.slice(j, j += 16), oh = hash;
      hash = hash.slice(0, 8);
      for (i = 0; i < 64; i++) {
        var w15 = w[i - 15], w2 = w[i - 2], a = hash[0], e = hash[4];
        var t1 = hash[7] + (rr(e, 6) ^ rr(e, 11) ^ rr(e, 25)) + ((e & hash[5]) ^ (~e & hash[6])) + k[i] +
          (w[i] = (i < 16) ? w[i] : (w[i - 16] + (rr(w15, 7) ^ rr(w15, 18) ^ (w15 >>> 3)) + w[i - 7] + (rr(w2, 17) ^ rr(w2, 19) ^ (w2 >>> 10))) | 0);
        var t2 = (rr(a, 2) ^ rr(a, 13) ^ rr(a, 22)) + ((a & hash[1]) ^ (a & hash[2]) ^ (hash[1] & hash[2]));
        hash = [(t1 + t2) | 0].concat(hash);
        hash[4] = (hash[4] + t1) | 0;
      }
      for (i = 0; i < 8; i++) hash[i] = (hash[i] + oh[i]) | 0;
    }
    for (i = 0; i < 8; i++) for (j = 3; j + 1; j--) { var b = (hash[i] >> (j * 8)) & 255; res += (b < 16 ? "0" : "") + b.toString(16); }
    return res;
  }

  var root = document.documentElement;
  root.classList.add("ag-locked");
  var css = document.createElement("style");
  css.id = "ag-style";
  css.textContent =
    "html.ag-locked{overflow:hidden!important}html.ag-locked body{visibility:hidden!important}" +
    "#ag-gate{position:fixed;inset:0;z-index:2147483647;background:#f3f5f9;display:flex;align-items:center;justify-content:center;padding:20px;box-sizing:border-box;visibility:visible!important;" +
    "font-family:-apple-system,BlinkMacSystemFont,'PingFang TC','Noto Sans TC','Microsoft JhengHei',sans-serif}" +
    "#ag-gate *{box-sizing:border-box}" +
    "#ag-gate form{width:100%;max-width:360px;background:#fff;border-radius:16px;box-shadow:0 10px 30px rgba(20,40,80,.12);padding:28px 24px}" +
    "#ag-gate h1{margin:0 0 20px;font-size:20px;font-weight:700;color:#1f2d3d;text-align:center;letter-spacing:.5px}" +
    "#ag-gate label{display:block;font-size:14px;color:#4a5568;margin:0 0 6px}" +
    "#ag-gate input{display:block;width:100%;height:46px;border:1px solid #cbd5e0;border-radius:10px;padding:0 12px;font-size:16px;margin:0 0 14px;background:#fff;color:#1a202c;outline:none}" +
    "#ag-gate input:focus{border-color:#3b6fd8;box-shadow:0 0 0 3px rgba(59,111,216,.18)}" +
    "#ag-gate button{width:100%;height:48px;border:0;border-radius:10px;background:#2f5fc4;color:#fff;font-size:17px;font-weight:600;cursor:pointer;margin-top:4px}" +
    "#ag-gate button:active{background:#244c9f}" +
    "#ag-gate .ag-err{min-height:20px;color:#d93025;font-size:14px;text-align:center;margin:10px 0 0}";
  (document.head || root).appendChild(css);

  var gate = document.createElement("div");
  gate.id = "ag-gate";
  gate.setAttribute("role", "dialog");
  gate.setAttribute("aria-modal", "true");
  gate.innerHTML =
    '<form autocomplete="on" novalidate>' +
    '<h1>請輸入帳號密碼登入</h1>' +
    '<label for="ag-user">帳號</label>' +
    '<input id="ag-user" name="username" type="text" autocomplete="username" autocapitalize="off" autocorrect="off" spellcheck="false" required>' +
    '<label for="ag-pass">密碼</label>' +
    '<input id="ag-pass" name="password" type="password" autocomplete="current-password" required>' +
    '<button type="submit">登入</button>' +
    '<p class="ag-err" aria-live="polite"></p>' +
    '</form>';
  root.appendChild(gate);

  var form = gate.querySelector("form"), u = gate.querySelector("#ag-user"), p = gate.querySelector("#ag-pass"), err = gate.querySelector(".ag-err");
  setTimeout(function () { try { u.focus(); } catch (e) {} }, 50);
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var hv = sha256("ag1|" + String(u.value || "").trim() + "|" + String(p.value || ""));
    if (hv === H) {
      try { window.localStorage.setItem(KEY, H); } catch (e) {}
      if (gate.parentNode) gate.parentNode.removeChild(gate);
      root.classList.remove("ag-locked");
      try { window.dispatchEvent(new Event("resize")); } catch (e) {}
    } else {
      err.textContent = "帳號或密碼錯誤，請再試一次";
      p.value = "";
      p.focus();
    }
  });
})();
