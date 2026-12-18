/* global System */
// Grafana panel plugin: shows a SiteRM topology diagram.
//
// The diagram JSON is fetched through the datasource proxy (the service authenticates to the
// SiteRM frontends with its own tokens) and handed to the viewer, which runs in the plugin's own
// frame. The frame is a static plugin asset, so it is same-origin with Grafana and the proxy's
// script restrictions do not apply to it.
System.register(["react", "@grafana/data", "@grafana/runtime"], (exports) => {
  var React, PanelPlugin, runtime;

  return {
    setters: [
      (module) => {
        React = module.default ? Object.assign({}, module, module.default) : module;
      },
      (module) => {
        PanelPlugin = module.PanelPlugin;
      },
      (module) => {
        runtime = module;
      },
    ],
    execute: () => {
      var h = React.createElement;
      var PLUGIN_ID = "sdnsense-siterm-topology-panel";
      var VIEWER = "/public/plugins/" + PLUGIN_ID + "/viewer.html";
      var RETRIES = 6;
      var RETRY_MS = 10000;

      // Panel options are not interpolated for plugin panels, so dashboard variables are resolved here.
      function interpolate(value) {
        if (!value) {
          return "";
        }
        return runtime.getTemplateSrv().replace(String(value));
      }

      function proxyUrl(options) {
        var uid = interpolate(options.uid) || "siterm-topology";
        var url = "/api/datasources/proxy/uid/" + encodeURIComponent(uid) + "/";
        url += options.world ? "global-topology" : "topology/" + encodeURIComponent(interpolate(options.site));
        var query = [];
        var path = interpolate(options.path);
        var sites = interpolate(options.sites);
        if (path) {
          query.push("path=" + encodeURIComponent(path));
        }
        if (sites) {
          query.push("sites=" + encodeURIComponent(sites));
        }
        if (interpolate(options.view) === "full") {
          query.push("view=full");
        }
        query.push("format=json");
        return url + "?" + query.join("&");
      }

      var Panel = function (props) {
        var options = props.options || {};
        var frame = React.useRef(null);
        var diagram = React.useRef(null);
        var state = React.useState({ error: null, ready: false });
        var setState = state[1];
        var site = options.site || "";

        React.useEffect(
          function () {
            var cancelled = false;
            diagram.current = null;
            var attempt = 0;

            function send() {
              if (!state.ready || !diagram.current || !frame.current || !frame.current.contentWindow) {
                return;
              }
              frame.current.contentWindow.postMessage({ type: "siterm-topology", diagram: diagram.current }, window.location.origin);
            }

            function load() {
              if (cancelled) {
                return;
              }
              runtime
                .getBackendSrv()
                .get(proxyUrl(options))
                .then(function (data) {
                  if (cancelled) {
                    return;
                  }
                  diagram.current = data;
                  setState({ error: null, ready: state.ready });
                  send();
                })
                .catch(function (err) {
                  if (cancelled) {
                    return;
                  }
                  attempt += 1;
                  if (attempt < RETRIES) {
                    // The service builds the combined diagram in the background and answers 503
                    // while it does, so a few tries over the first minute are needed.
                    setTimeout(load, RETRY_MS);
                    return;
                  }
                  setState({ error: err && err.statusText ? err.statusText : "the topology is not available", ready: state.ready });
                });
            }

            load();
            return function () {
              cancelled = true;
            };
          },
          [site, options.world, options.path, options.sites, options.view, options.uid, state.ready]
        );

        React.useEffect(
          function () {
            function onMessage(event) {
              if (event.origin !== window.location.origin) {
                return;
              }
              if (!event.data || event.data.type !== "siterm-topology-ready") {
                return;
              }
              setState({ error: null, ready: true });
            }
            window.addEventListener("message", onMessage);
            return function () {
              window.removeEventListener("message", onMessage);
            };
          },
          []
        );

        React.useEffect(
          function () {
            if (!state.ready || !diagram.current || !frame.current || !frame.current.contentWindow) {
              return;
            }
            frame.current.contentWindow.postMessage({ type: "siterm-topology", diagram: diagram.current }, window.location.origin);
          },
          [state.ready, diagram.current]
        );

        if (state.error) {
          return h(
            "div",
            { style: { padding: "8px", fontSize: "12px", color: "#d8d9da" } },
            state.error
          );
        }
        return h("iframe", {
          src: VIEWER,
          title: "SiteRM topology",
          ref: frame,
          // The frame may load before this panel mounts, so its load event is the reliable signal.
          onLoad: function () {
            setState({ error: null, ready: true });
          },
          style: { display: "block", width: "100%", height: "100%", border: "0", background: "#f4f5f7" },
        });
      };

      Panel.displayName = "SiteRMTopologyPanel";

      Panel.defaultOptions = {
        site: "",
        path: "",
        sites: "",
        view: "sites",
        world: false,
        uid: "siterm-topology",
      };

      var plugin = new PanelPlugin(Panel).setPanelOptions(function (builder) {
        builder.addTextInput({ path: "site", name: "Site name", defaultValue: "" });
        builder.addTextInput({ path: "sites", name: "Site pattern (regular expression)", defaultValue: ".*" });
        builder.addTextInput({ path: "path", name: "Active connection id", defaultValue: "" });
        builder.addTextInput({ path: "view", name: "View (sites or full)", defaultValue: "sites" });
        builder.addBooleanSwitch({ path: "world", name: "All sites in one diagram", defaultValue: false });
        builder.addTextInput({ path: "uid", name: "Datasource uid", defaultValue: "siterm-topology" });
      });
      // Grafana loads a panel plugin through its "plugin" export.
      exports("plugin", plugin);
    },
  };
});
