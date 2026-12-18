/* global System */
// Grafana panel plugin: shows a SiteRM topology diagram.
//
// The frame loads the diagram from the datasource proxy itself: it runs on Grafana's origin, so the
// request carries the session and the proxy adds the credentials of the topology service. The panel
// only hands the frame the address of the diagram.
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
      // The version keeps the browser from serving a cached viewer frame.
      var VERSION = "1.0.2";
      var VIEWER = "/public/plugins/" + PLUGIN_ID + "/viewer.html?v=" + VERSION;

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
        return h("iframe", {
          src: VIEWER + "&src=" + encodeURIComponent(proxyUrl(options)),
          title: "SiteRM topology",
          ref: frame,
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
