import { useAuth } from '@/features/auth/AuthContext';
import { initialsOf } from './format';

/** Who is signed in, in the top bar. Not clickable: Account settings and Log out are in the sidebar. */
export function UserBadge() {
  const { user } = useAuth();
  if (!user) return null;
  return (
    <span className="user" title={user.name}>
      <span className="avatar" aria-hidden="true">{initialsOf(user.name)}</span>
      <span className="user-name">{user.name}</span>
    </span>
  );
}
