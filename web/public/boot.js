/* While a new version of the site goes online, a page can ask for a file that is not there yet. Then fetch it freshly and load again. */
(function () {
  var KEY = "jagrith-tries";
  function again(address) {
    var tries = 0;
    try { tries = Number(sessionStorage.getItem(KEY)) || 0; if (tries >= 6) return; sessionStorage.setItem(KEY, String(tries + 1)); } catch (e) { return; }
    var load = function () { setTimeout(function () { location.reload(); }, 800 + tries * 1500); };
    if (address) fetch(address, { cache: "reload" }).then(load, load); else load();
  }
  window.addEventListener("error", function (e) {
    var at = e.target && (e.target.src || e.target.href);
    if (typeof at === "string" && at.indexOf("/assets/") > 0) again(at);
  }, true);
  window.addEventListener("vite:preloadError", function (e) { e.preventDefault(); again(""); });
  window.addEventListener("load", function () { setTimeout(function () { var root = document.getElementById("root"); if (root && root.childElementCount) try { sessionStorage.removeItem(KEY); } catch (e) { /* private window */ } }, 4000); });
})();
