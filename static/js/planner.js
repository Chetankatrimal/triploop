/* TripLoop interactive planner (Leaflet.js + Django JSON APIs) */
(function () {
  const cfg = window.TRIPLOOP_CONFIG || {};
  const suggestions = cfg.suggestions || {};
  const preload = cfg.preload || null;
  const csrfToken = cfg.csrfToken || "";

  let activeCity = (cfg.cities && cfg.cities[0]) || "Goa";
  let travelMode = "bike";
  let hotel = null; // { name, lat, lng }
  let stops = []; // [{ name, lat, lng }]
  let lastResult = null;
  let pinTarget = "stop"; // "hotel" or "stop" when clicking map

  // Initialize Leaflet map centered on Goa by default
  const map = L.map("map", { scrollWheelZoom: true }).setView([15.545, 73.76], 11);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  }).addTo(map);

  const markerLayer = L.layerGroup().addTo(map);
  const routeLayer = L.layerGroup().addTo(map);
  let gpsMarker = null;

  function makePin(label, isHotel) {
    return L.divIcon({
      className: "",
      html: `<div class="tl-pin ${isHotel ? "hotel" : ""}">${label}</div>`,
      iconSize: isHotel ? [32, 32] : [28, 28],
      iconAnchor: isHotel ? [16, 16] : [14, 14],
    });
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
  }

  function setStatus(msg, isError = false) {
    const el = document.getElementById("planner-status");
    if (!el) return;
    el.textContent = msg || "";
    el.className = msg ? (isError ? "alert alert-error" : "alert alert-success") : "";
    el.style.display = msg ? "block" : "none";
  }

  function renderCityTabs() {
    const wrap = document.getElementById("city-tabs");
    if (!wrap) return;
    const cities = Object.keys(suggestions);
    wrap.innerHTML = "";
    cities.forEach((city) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "city-tab" + (city === activeCity ? " active" : "");
      btn.textContent = city;
      btn.addEventListener("click", () => {
        activeCity = city;
        renderCityTabs();
        renderSuggestionChips();
        const items = suggestions[city] || [];
        if (items.length && !stops.length && !hotel) {
          map.setView([items[0].lat, items[0].lng], 12);
        }
      });
      wrap.appendChild(btn);
    });
  }

  function isStopAdded(name) {
    return stops.some((s) => s.name.toLowerCase() === name.toLowerCase());
  }

  function renderSuggestionChips() {
    const stayWrap = document.getElementById("stay-chips");
    const spotWrap = document.getElementById("spot-chips");
    if (!stayWrap || !spotWrap) return;

    const list = suggestions[activeCity] || [];
    stayWrap.innerHTML = "";
    spotWrap.innerHTML = "";

    list.forEach((item) => {
      const chip = document.createElement("button");
      chip.type = "button";
      if (item.is_stay) {
        const isCurrent = hotel && hotel.name.toLowerCase() === item.name.toLowerCase();
        chip.className = "chip stay-chip" + (isCurrent ? " added" : "");
        chip.textContent = (isCurrent ? "✓ " : "Stay: ") + item.name;
        chip.title = item.note || "Set as your hotel/stay";
        chip.addEventListener("click", () => {
          hotel = { name: item.name, lat: item.lat, lng: item.lng };
          lastResult = null;
          renderSelections();
          renderMapMarkers();
          hideResults();
        });
        stayWrap.appendChild(chip);
      } else {
        const added = isStopAdded(item.name);
        chip.className = "chip" + (added ? " added" : "");
        chip.textContent = (added ? "✓ " : "+ ") + item.name;
        chip.title = item.note || item.category;
        chip.addEventListener("click", () => {
          if (isStopAdded(item.name)) {
            stops = stops.filter((s) => s.name.toLowerCase() !== item.name.toLowerCase());
          } else if (stops.length < 20) {
            stops.push({ name: item.name, lat: item.lat, lng: item.lng });
          } else {
            setStatus("Maximum 20 stops per loop.", true);
            return;
          }
          lastResult = null;
          renderSelections();
          renderSuggestionChips();
          renderMapMarkers();
          hideResults();
        });
        spotWrap.appendChild(chip);
      }
    });
  }

  function renderSelections() {
    const stayBox = document.getElementById("selected-stay");
    if (stayBox) {
      if (hotel) {
        stayBox.style.display = "flex";
        stayBox.innerHTML = `
          <div class="stop-left">
            <span class="stop-badge hotel">H</span>
            <span class="stop-name">${escapeHtml(hotel.name)}</span>
          </div>
          <button type="button" class="icon-btn" id="clear-hotel-btn" title="Remove stay">&times;</button>
        `;
        document.getElementById("clear-hotel-btn").addEventListener("click", () => {
          hotel = null;
          lastResult = null;
          renderSelections();
          renderSuggestionChips();
          renderMapMarkers();
          hideResults();
        });
      } else {
        stayBox.style.display = "none";
      }
    }

    const listEl = document.getElementById("stops-list");
    const countEl = document.getElementById("stop-count");
    if (countEl) countEl.textContent = `${stops.length} / 20`;
    if (listEl) {
      listEl.innerHTML = "";
      if (!stops.length) {
        listEl.innerHTML = `<li class="muted small" style="padding:0.4rem 0;">No places added yet. Tap suggestions above, search, or click the map.</li>`;
      } else {
        stops.forEach((s, idx) => {
          const li = document.createElement("li");
          li.className = "stop-item";
          li.innerHTML = `
            <div class="stop-left">
              <span class="stop-badge">${idx + 1}</span>
              <span class="stop-name">${escapeHtml(s.name)}</span>
            </div>
            <button type="button" class="icon-btn" title="Remove stop">&times;</button>
          `;
          li.querySelector("button").addEventListener("click", () => {
            stops.splice(idx, 1);
            lastResult = null;
            renderSelections();
            renderSuggestionChips();
            renderMapMarkers();
            hideResults();
          });
          listEl.appendChild(li);
        });
      }
    }
  }

  function renderMapMarkers(ordered = null) {
    markerLayer.clearLayers();
    routeLayer.clearLayers();
    const bounds = [];

    if (hotel) {
      L.marker([hotel.lat, hotel.lng], { icon: makePin("H", true) })
        .bindPopup(`<strong>Hotel / Stay</strong><br>${escapeHtml(hotel.name)}`)
        .addTo(markerLayer);
      bounds.push([hotel.lat, hotel.lng]);
    }

    const displayStops = ordered || stops;
    displayStops.forEach((s, idx) => {
      const label = ordered ? s.optimized_order : idx + 1;
      L.marker([s.lat, s.lng], { icon: makePin(label, false) })
        .bindPopup(`<strong>${label}. ${escapeHtml(s.name)}</strong>`)
        .addTo(markerLayer);
      bounds.push([s.lat, s.lng]);
    });

    if (ordered && hotel && ordered.length) {
      const coords = [[hotel.lat, hotel.lng]];
      ordered.forEach((s) => coords.push([s.lat, s.lng]));
      coords.push([hotel.lat, hotel.lng]);
      L.polyline(coords, {
        color: "#0f5156",
        weight: 4,
        opacity: 0.85,
        dashArray: "8, 6",
      }).addTo(routeLayer);
    }

    if (bounds.length === 1) {
      map.setView(bounds[0], 13);
    } else if (bounds.length > 1) {
      map.fitBounds(bounds, { padding: [44, 44] });
    }
  }

  function hideResults() {
    const panel = document.getElementById("results-card");
    if (panel) panel.style.display = "none";
  }

  function renderResults(res) {
    const panel = document.getElementById("results-card");
    if (!panel) return;
    panel.style.display = "block";

    document.getElementById("res-total-km").textContent = `${res.total_km} km`;
    document.getElementById("res-total-min").textContent = `${res.total_minutes} min`;
    document.getElementById("res-saved").textContent =
      res.km_saved > 0 ? `${res.km_saved} km` : "Already optimal";
    document.getElementById("res-fuel").textContent = `₹${res.estimated_fuel_inr}`;

    const sourceNote = document.getElementById("res-source-note");
    if (sourceNote) {
      sourceNote.textContent = res.uses_live_matrix
        ? "Calculated using live OpenRouteService road distances + OR-Tools."
        : "Calculated using estimated road distances + OR-Tools (add ORS_API_KEY in .env for exact road data).";
    }

    const warnWrap = document.getElementById("res-warnings");
    if (warnWrap) {
      warnWrap.innerHTML = (res.warnings || [])
        .map((w) => `<div class="alert alert-warn" style="margin-bottom:0.75rem;">${escapeHtml(w)}</div>`)
        .join("");
    }

    const chainEl = document.getElementById("res-chain-list");
    chainEl.innerHTML = "";

    // Start at Hotel
    const startLi = document.createElement("li");
    startLi.className = "chain-step";
    startLi.innerHTML = `<div class="stop-left"><span class="stop-badge hotel">H</span><strong>${escapeHtml(res.hotel.name)}</strong></div><span class="chain-meta">Start</span>`;
    chainEl.appendChild(startLi);

    res.ordered_stops.forEach((s) => {
      const li = document.createElement("li");
      li.className = "chain-step";
      li.innerHTML = `
        <div class="stop-left">
          <span class="stop-badge">${s.optimized_order}</span>
          <span>${escapeHtml(s.name)}</span>
        </div>
        <span class="chain-meta">+${s.leg_km_from_prev} km · ${s.leg_minutes_from_prev} min</span>
      `;
      chainEl.appendChild(li);
    });

    // Return to Hotel
    const endLi = document.createElement("li");
    endLi.className = "chain-step";
    endLi.innerHTML = `
      <div class="stop-left"><span class="stop-badge hotel">H</span><strong>Back to ${escapeHtml(res.hotel.name)}</strong></div>
      <span class="chain-meta">+${res.return_leg_km} km · ${res.return_leg_minutes} min</span>
    `;
    chainEl.appendChild(endLi);

    // Google Maps navigation links
    const linksWrap = document.getElementById("res-gmaps-links");
    linksWrap.innerHTML = "";
    (res.google_maps_links || []).forEach((lnk) => {
      const a = document.createElement("a");
      a.href = lnk.url;
      a.target = "_blank";
      a.rel = "noopener";
      a.className = "btn btn-accent";
      a.textContent = lnk.label;
      linksWrap.appendChild(a);
    });

    // Pre-fill WhatsApp share button
    const waBtn = document.getElementById("res-whatsapp-btn");
    if (waBtn) {
      const lines = [
        `TripLoop Route (${activeCity} - ${travelMode === "bike" ? "Scooty/Bike" : "Car"}):`,
        `Start/End: ${res.hotel.name}`,
        ...res.ordered_stops.map((s) => `${s.optimized_order}. ${s.name} (+${s.leg_km_from_prev} km)`),
        `Total: ${res.total_km} km · ~${res.total_minutes} min`,
        res.google_maps_links && res.google_maps_links[0] ? res.google_maps_links[0].url : "",
      ];
      waBtn.href = `https://wa.me/?text=${encodeURIComponent(lines.filter(Boolean).join("\n"))}`;
    }

    const titleInput = document.getElementById("save-title");
    if (titleInput && !titleInput.value.trim()) {
      titleInput.value = `${activeCity} ${res.ordered_stops.length}-Stop Loop`;
    }

    renderMapMarkers(res.ordered_stops);
    panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  async function searchPlace(inputEl, resultsEl, onPick) {
    const q = inputEl.value.trim();
    if (q.length < 2) {
      setStatus("Type at least 2 letters to search.", true);
      return;
    }
    setStatus("");
    resultsEl.innerHTML = `<div class="search-item"><span>Searching...</span></div>`;
    resultsEl.classList.add("open");

    try {
      const resp = await fetch(
        `${cfg.searchUrl}?q=${encodeURIComponent(q)}&city=${encodeURIComponent(activeCity)}`
      );
      const data = await resp.json();
      const items = data.results || [];
      if (!items.length) {
        resultsEl.innerHTML = `<div class="search-item"><span>No match found. Try clicking directly on the map instead.</span></div>`;
        return;
      }
      resultsEl.innerHTML = "";
      items.forEach((item) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "search-item";
        btn.innerHTML = `<strong>${escapeHtml(item.name)}</strong><span>${escapeHtml(item.subtitle || "")}</span>`;
        btn.addEventListener("click", () => {
          onPick(item);
          inputEl.value = "";
          resultsEl.classList.remove("open");
        });
        resultsEl.appendChild(btn);
      });
    } catch (err) {
      resultsEl.innerHTML = `<div class="search-item"><span>Search failed. Check connection or click on the map.</span></div>`;
    }
  }

  // Wire up hotel search
  const hotelInput = document.getElementById("hotel-search-input");
  const hotelBtn = document.getElementById("hotel-search-btn");
  const hotelResults = document.getElementById("hotel-search-results");
  if (hotelBtn && hotelInput) {
    const runHotelSearch = () =>
      searchPlace(hotelInput, hotelResults, (item) => {
        hotel = { name: item.name, lat: item.lat, lng: item.lng };
        lastResult = null;
        renderSelections();
        renderSuggestionChips();
        renderMapMarkers();
        hideResults();
      });
    hotelBtn.addEventListener("click", runHotelSearch);
    hotelInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runHotelSearch();
      }
    });
  }

  // Wire up stop search
  const stopInput = document.getElementById("stop-search-input");
  const stopBtn = document.getElementById("stop-search-btn");
  const stopResults = document.getElementById("stop-search-results");
  if (stopBtn && stopInput) {
    const runStopSearch = () =>
      searchPlace(stopInput, stopResults, (item) => {
        if (stops.length >= 20) {
          setStatus("Maximum 20 stops per loop.", true);
          return;
        }
        stops.push({ name: item.name, lat: item.lat, lng: item.lng });
        lastResult = null;
        renderSelections();
        renderSuggestionChips();
        renderMapMarkers();
        hideResults();
      });
    stopBtn.addEventListener("click", runStopSearch);
    stopInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        runStopSearch();
      }
    });
  }

  // Travel mode toggle
  document.querySelectorAll(".mode-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      travelMode = btn.dataset.mode;
      document.querySelectorAll(".mode-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
    });
  });

  // Map click pin mode toggle
  const pinToggle = document.getElementById("pin-mode-btn");
  if (pinToggle) {
    pinToggle.addEventListener("click", () => {
      pinTarget = pinTarget === "stop" ? "hotel" : "stop";
      pinToggle.textContent = pinTarget === "hotel" ? "Map Click: Set Stay" : "Map Click: Add Stop";
    });
  }

  map.on("click", (e) => {
    const { lat, lng } = e.latlng;
    if (pinTarget === "hotel") {
      hotel = { name: `Pinned Stay (${lat.toFixed(4)}, ${lng.toFixed(4)})`, lat, lng };
    } else {
      if (stops.length >= 20) {
        setStatus("Maximum 20 stops per loop.", true);
        return;
      }
      stops.push({ name: `Pinned Spot ${stops.length + 1}`, lat, lng });
    }
    lastResult = null;
    renderSelections();
    renderMapMarkers();
    hideResults();
  });

  // Live GPS "My Location" button (free browser Geolocation API)
  const gpsBtn = document.getElementById("gps-btn");
  if (gpsBtn) {
    gpsBtn.addEventListener("click", () => {
      if (!navigator.geolocation) {
        setStatus("Your browser does not support GPS location.", true);
        return;
      }
      gpsBtn.textContent = "Locating...";
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          gpsBtn.textContent = "My Location";
          const latlng = [pos.coords.latitude, pos.coords.longitude];
          if (gpsMarker) map.removeLayer(gpsMarker);
          gpsMarker = L.circleMarker(latlng, {
            radius: 8,
            fillColor: "#1d6ce0",
            color: "#ffffff",
            weight: 3,
            fillOpacity: 0.95,
          })
            .bindPopup("You are here")
            .addTo(map);
          map.setView(latlng, 13);
        },
        () => {
          gpsBtn.textContent = "My Location";
          setStatus("Could not access GPS location. Check browser permission.", true);
        }
      );
    });
  }

  // Build Best Loop button
  const optBtn = document.getElementById("optimize-btn");
  if (optBtn) {
    optBtn.addEventListener("click", async () => {
      if (!hotel) {
        setStatus("Please pick a hotel or stay location first.", true);
        return;
      }
      if (stops.length < 2) {
        setStatus("Please add at least 2 places to visit.", true);
        return;
      }
      setStatus("");
      optBtn.disabled = true;
      optBtn.textContent = "Finding best loop...";

      try {
        const resp = await fetch(cfg.optimizeUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({ hotel, stops, travel_mode: travelMode }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          setStatus(data.error || "Could not optimize route.", true);
        } else {
          lastResult = data;
          renderResults(data);
        }
      } catch (err) {
        setStatus("Network error while optimizing loop.", true);
      } finally {
        optBtn.disabled = false;
        optBtn.textContent = "Build Best Loop";
      }
    });
  }

  // Save / Publish Trip button
  const saveBtn = document.getElementById("save-trip-btn");
  if (saveBtn) {
    saveBtn.addEventListener("click", async () => {
      if (!lastResult) {
        setStatus("Build the best loop first before saving.", true);
        return;
      }
      const title = (document.getElementById("save-title").value || "").trim();
      const description = (document.getElementById("save-desc").value || "").trim();
      const isPublic = document.getElementById("save-public").checked;

      saveBtn.disabled = true;
      saveBtn.textContent = "Saving...";
      try {
        const resp = await fetch(cfg.saveUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({
            title,
            destination: activeCity,
            description,
            travel_mode: travelMode,
            is_public: isPublic,
            hotel,
            stops,
          }),
        });
        const data = await resp.json();
        if (resp.status === 401) {
          setStatus("Please log in or sign up to save and publish trips.", true);
          saveBtn.disabled = false;
          saveBtn.textContent = "Save Trip";
          return;
        }
        if (!resp.ok) {
          setStatus(data.error || "Failed to save trip.", true);
          saveBtn.disabled = false;
          saveBtn.textContent = "Save Trip";
          return;
        }
        window.location.href = data.url;
      } catch (err) {
        setStatus("Network error while saving trip.", true);
        saveBtn.disabled = false;
        saveBtn.textContent = "Save Trip";
      }
    });
  }

  // Preload demo/cloned trip if present
  if (preload) {
    activeCity = preload.destination || activeCity;
    travelMode = preload.travel_mode || "bike";
    hotel = preload.hotel || null;
    stops = preload.stops || [];
    const titleEl = document.getElementById("save-title");
    if (titleEl && preload.title) titleEl.value = preload.title;
  }

  renderCityTabs();
  renderSuggestionChips();
  renderSelections();
  renderMapMarkers();
})();
