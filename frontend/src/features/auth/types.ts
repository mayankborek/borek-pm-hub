export type Role = 'pm' | 'developer' | 'client' | 'admin' | 'account_manager' | 'manager';

export interface User {
  id: string;
  name: string;
  email: string;
  role: Role;
  /** 'microsoft' accounts have no password here: password change and reset are not offered. */
  signInMethod: 'microsoft' | 'password';
}
