/* Structured error panel for request failures, built from JauntCore.formatErrorEnvelope. */
(function () {
  "use strict";

  var Jaunt = window.Jaunt;
  if (!Jaunt) { return; }

  function $(id) { return document.getElementById(id); }

  function showRequestError(model, retry) {
    $("error-title").textContent = model.title + (model.status ? " (HTTP " + model.status + ", " + model.code + ")" : " (" + model.code + ")");
    $("error-message").textContent = model.message;
    $("error-recovery").textContent = model.recovery;
    var list = $("error-details");
    list.textContent = "";
    (model.details || []).forEach(function (line) {
      var dt = document.createElement("dt");
      dt.textContent = line[0];
      var dd = document.createElement("dd");
      dd.textContent = line[1];
      list.appendChild(dt);
      list.appendChild(dd);
    });
    list.hidden = !(model.details && model.details.length);
    Jaunt.setRetryAction(retry);
    $("error-retry").textContent = model.retry === "health" ? "Re-check health" : "Retry request";
    $("error-panel").hidden = false;
  }

  Jaunt.showRequestError = showRequestError;
})();
