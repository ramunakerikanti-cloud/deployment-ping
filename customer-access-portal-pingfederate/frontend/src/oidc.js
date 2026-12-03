import { UserManager, WebStorageStateStore } from 'oidc-client-ts';
import config from './config';

const authority = config.OIDC_AUTHORITY.replace(/\/$/, '');
const userManager = new UserManager({
  authority,
  metadataUrl: `${authority}/.well-known/openid-configuration`,
  client_id: config.OIDC_CLIENT_ID,
  redirect_uri: config.OIDC_REDIRECT_URI,
  post_logout_redirect_uri: config.OIDC_POST_LOGOUT_REDIRECT_URI,
  response_type: 'code',
  scope: config.OIDC_SCOPE || 'openid profile email',
  loadUserInfo: false,
  automaticSilentRenew: false,
  monitorSession: false,
  userStore: new WebStorageStateStore({ store: window.localStorage })
});

export default userManager;
