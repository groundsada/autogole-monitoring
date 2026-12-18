// Grafana panel plugin: shows a SiteRM topology diagram.
//
// The diagram JSON is fetched through the datasource proxy (the service authenticates to the
// SiteRM frontends with its own tokens), and handed to the viewer that runs in the plugin's own
// frame. The frame is a static plugin asset, so it is same-origin with Grafana and the proxy's
// script restrictions do not apply to it.
System.register(['react', '@grafana/runtime'], function (exports, _react, _grafanaRuntime) {
  'use strict';

  var react = _react.default || _react;
  var e = react.createElement;
  var runtime = _grafanaRuntime;

  var PLUGIN_ID = 'sdnsense-siterm-topology-panel';
  var VIEWER = '/public/plugins/' + PLUGIN_ID + '/viewer.html';

  function proxyUrl(options, site) {
    var uid = options.uid || 'siterm-topology';
    var url = '/api/datasources/proxy/uid/' + encodeURIComponent(uid) + '/';
    if (options.world) {
      url += 'global-topology';
    } else {
      url += 'topology/' + encodeURIComponent(site || options.site || '');
    }
    var query = [];
    if (options.path) {
      query.push('path=' + encodeURIComponent(options.path));
    }
    if (options.sites) {
      query.push('sites=' + encodeURIComponent(options.sites));
    }
    if (options.view === 'full') {
      query.push('view=full');
    }
    query.push('format=json');
    return url + '?' + query.join('&');
  }

  var Panel = function (props) {
    var options = props.options || {};
    var frame = react.useRef(null);
    var diagram = react.useRef(null);
    var [error, setError] = react.useState(null);
    var [ready, setReady] = react.useState(false);

    var site = options.site || '';

    react.useEffect(
      function () {
        var cancelled = false;
        diagram.current = null;
        setError(null);
        // The service builds the combined diagram in the background and answers 503 while it
        // does, so a few tries spread over the first minute are needed.
        var attempt = 0;
        function load() {
          if (cancelled) return;
          runtime
            .getBackendSrv()
            .get(proxyUrl(options, site))
            .then(function (data) {
              if (cancelled) return;
              diagram.current = data;
              setError(null);
              send();
            })
            .catch(function (err) {
              if (cancelled) return;
              attempt += 1;
              if (attempt < 6) {
                setTimeout(load, 10000);
                return;
              }
              setError(err && err.statusText ? err.statusText : 'the topology is not available');
            });
        }
        load();
        return function () {
          cancelled = true;
        };
      },
      [site, options.world, options.path, options.sites, options.view, options.uid]
    );

    react.useEffect(
      function () {
        function onMessage(event) {
          if (event.origin !== window.location.origin) return;
          if (!event.data || event.data.type !== 'siterm-topology-ready') return;
          setReady(true);
          send();
        }
        window.addEventListener('message', onMessage);
        return function () {
          window.removeEventListener('message', onMessage);
        };
      },
      []
    );

    function send() {
      if (!ready || !diagram.current || !frame.current || !frame.current.contentWindow) return;
      frame.current.contentWindow.postMessage(
        { type: 'siterm-topology', diagram: diagram.current },
        window.location.origin
      );
    }

    var body = error
      ? e('div', { className: 'siterm-panel-error' }, error)
      : e('iframe', {
          className: 'siterm-panel-frame',
          src: VIEWER,
          title: 'SiteRM topology',
          ref: frame,
        });

    return e('div', { className: 'siterm-panel' }, body);
  };

  Panel.displayName = 'SiteRMTopologyPanel';

  Panel.defaultOptions = {
    site: '',
    path: '',
    sites: '',
    view: 'sites',
    world: false,
    uid: 'siterm-topology',
  };

  exports.Panel = Panel;
});
