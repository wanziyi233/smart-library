(function () {
  "use strict";

  // 移动端侧边栏
  var body = document.body;
  var toggle = document.querySelector("[data-toggle-nav]");
  var overlay = document.querySelector("[data-close-nav]");
  if (toggle) {
    toggle.addEventListener("click", function () {
      body.classList.toggle("nav-open");
    });
  }
  if (overlay) {
    overlay.addEventListener("click", function () {
      body.classList.remove("nav-open");
    });
  }

  // 提示消息：关闭与自动收起
  document.querySelectorAll(".flash").forEach(function (el) {
    var close = el.querySelector(".flash-close");
    if (close) {
      close.addEventListener("click", function () { el.remove(); });
    }
    if (!el.classList.contains("flash-error")) {
      window.setTimeout(function () {
        el.classList.add("flash-leave");
        window.setTimeout(function () { el.remove(); }, 260);
      }, 7000);
    }
  });

  // 危险/重要操作二次确认
  document.addEventListener("submit", function (event) {
    var form = event.target;
    var button = event.submitter;
    var message = (button && button.getAttribute("data-confirm")) || form.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
      event.preventDefault();
    }
  });

  // 长下拉框筛选：输入关键词过滤 option
  document.querySelectorAll(".select-filter").forEach(function (input) {
    var target = document.querySelector(input.getAttribute("data-target"));
    if (!target) return;
    var options = Array.prototype.slice.call(target.options);
    input.addEventListener("input", function () {
      var keyword = input.value.trim().toLowerCase();
      target.size = keyword ? Math.min(Math.max(options.length, 2), 8) : 0;
      options.forEach(function (option, index) {
        if (index === 0) return;
        option.hidden = keyword !== "" && option.textContent.toLowerCase().indexOf(keyword) === -1;
      });
      if (keyword) {
        var firstVisible = options.find(function (option, index) {
          return index > 0 && !option.hidden && !option.disabled;
        });
        if (firstVisible) target.value = firstVisible.value;
      }
    });
    input.addEventListener("blur", function () { target.size = 0; });
  });

  // 关闭已展开的遗失登记浮层
  document.addEventListener("click", function (event) {
    document.querySelectorAll("details.inline-details[open]").forEach(function (details) {
      if (!details.contains(event.target)) details.removeAttribute("open");
    });
  });
})();
