import borekLogo from '@/assets/borek-logo.png';
import heroArt from '@/assets/login-hero.jpg';

/** Photo side of every sign-in screen: logo on top, headline at the bottom. */
export function AuthHero({ title, text }: { title: string; text: string }) {
  return (
    <section className="hero" style={{ backgroundImage: `url(${heroArt})` }}>
      <img className="logo" src={borekLogo} alt="Borek Solutions Group" />
      <div className="copy">
        <h1>{title}</h1>
        <p>{text}</p>
      </div>
    </section>
  );
}
