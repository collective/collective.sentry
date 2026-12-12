// A page that fails on the server, for test_stack.py.
const Broken = () => {
  throw new Error('sentry-test volto');
};

export default function applyConfig(config) {
  config.addonRoutes = [
    ...config.addonRoutes,
    { path: '/sentry-test-error/:id', component: Broken },
  ];
  return config;
}
