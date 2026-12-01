(function () {
  "use strict";
  var el = document.getElementById("poweroutage-map");
  var dataEl = document.getElementById("poweroutage-data");
  if (!el || !dataEl || typeof L === "undefined") return;
  var data = JSON.parse(dataEl.textContent) || {};
  var dark = document.documentElement.getAttribute("data-bs-theme") === "dark";
  var key = data.carto_key;
  var tiles, attribution;
  if (key) {
    tiles = "https://basemaps.cartocdn.com/rastertiles/" + (dark ? "dark_all" : "voyager") +
      "/{z}/{x}/{y}{r}.png?key=" + encodeURIComponent(key);
    attribution = "&copy; OpenStreetMap contributors &copy; CARTO";
  } else {
    tiles = dark
      ? "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
      : "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
    attribution = dark
      ? "&copy; OpenStreetMap contributors &copy; CARTO"
      : "&copy; OpenStreetMap contributors";
  }

  var map = L.map(el, { scrollWheelZoom: false });
  L.tileLayer(tiles, { maxZoom: 18, attribution: attribution }).addTo(map);
  var bounds = L.latLngBounds([]);
  var MILE = 1609.344;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function popup(o) {
    var lines = ["<strong>" + esc(o.utility) + "</strong>", esc(o.meters) + " customers out"];
    if (o.cause) lines.push("Cause: " + esc(o.cause));
    if (o.restore) lines.push("Est. restore: " + esc(new Date(o.restore).toLocaleString()));
    if (o.distance != null) lines.push(esc(o.distance.toFixed(1)) + " mi from site");
    return lines.join("<br>");
  }

  var count = 0, meters = 0;
  (data.outages || []).forEach(function (o) {
    count += 1;
    meters += o.meters || 0;
    if (o.lat != null && o.lon != null) {
      var m = L.circleMarker([o.lat, o.lon], {
        radius: Math.max(4, Math.min(30, 3 * Math.sqrt(o.meters || 1))),
        color: "#e8590c", fillColor: "#fd7e14", fillOpacity: 0.55, weight: 1
      }).bindPopup(popup(o)).addTo(map);
      bounds.extend(m.getLatLng());
    } else if (o.geometry) {
      var g = L.geoJSON(o.geometry, {
        style: { color: "#e8590c", weight: 1, fillColor: "#fd7e14", fillOpacity: 0.15, dashArray: "4" }
      }).bindTooltip("County-level report").bindPopup(popup(o)).addTo(map);
      bounds.extend(g.getBounds());
    }
  });

  (data.sites || []).forEach(function (s) {
    var pin = L.circleMarker([s.lat, s.lon], {
      radius: 7, color: "#fff", weight: 2, fillColor: "#1c7ed6", fillOpacity: 1
    }).bindTooltip(esc(s.name)).addTo(map);
    bounds.extend(pin.getLatLng());
  });

  if (data.center && data.radius_miles) {
    var ring = L.circle(data.center, {
      radius: data.radius_miles * MILE, color: "#adb5bd", weight: 1.5, dashArray: "6 6", fill: false
    }).addTo(map);
    map.fitBounds(ring.getBounds(), { padding: [10, 10] });
  } else if (bounds.isValid()) {
    map.fitBounds(bounds, { padding: [20, 20], maxZoom: 13 });
  } else {
    map.setView([44.0, -120.5], 6);
  }

  var footer = document.getElementById("poweroutage-footer");
  if (footer && data.radius_miles) {
    footer.textContent = count + " outages · " + meters + " meters out within " + data.radius_miles + " miles";
  } else if (footer) {
    footer.textContent = count + " outages · " + meters + " meters out";
  }
})();
