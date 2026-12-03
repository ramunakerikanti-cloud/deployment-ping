const config = window.__APP_CONFIG__;
if (!config) {
  throw new Error('Runtime configuration was not loaded. Check /runtime-config.js and the Helm route-discovery Job.');
}
export default config;
