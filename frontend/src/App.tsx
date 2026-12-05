import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowDownLeft, ArrowLeft, ArrowRight, ArrowUpRight, Banknote, Bell, Building2, Check,
  CircleCheck, FileText, Grid2X2, Handshake, Home, LogOut, Menu, Moon, Plus, Receipt,
  Shield, Sun, UserRound, Users, Wallet, X,
} from "lucide-react";
import { api, Dashboard, getToken, Row, setToken, User, UserRole } from "./api";
import { navigation, Resource, resources } from "./resources";

const icons = {
  home: Home,
  users: Users,
  building: Building2,
  grid: Grid2X2,
  handshake: Handshake,
  user: UserRound,
  file: FileText,
  receipt: Receipt,
  shield: Shield,
};

function money(value: unknown) {
  return new Intl.NumberFormat("en-KE", { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    .format(Number(value ?? 0));
}

function displayDate(value: unknown) {
  if (!value) return "—";
  const parsed = new Date(String(value));
  if (Number.isNaN(parsed.getTime())) return String(value);
  return parsed.toLocaleDateString("en-KE", { day: "2-digit", month: "short", year: "numeric" });
}

function App() {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(Boolean(getToken()));
  const [page, setPage] = useState("dashboard");
  const [pageHistory, setPageHistory] = useState<string[]>([]);
  const [publicPage, setPublicPage] = useState<"landing" | "login" | "register">("landing");
  const [mobileNav, setMobileNav] = useState(false);
  const [theme, setTheme] = useState<"light" | "dark">(() =>
    localStorage.getItem("rentsoko-theme") === "dark" ? "dark" : "light",
  );

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("rentsoko-theme", theme);
  }, [theme]);

  useEffect(() => {
    if (!getToken()) return;
    api<User>("/auth/me")
      .then(setUser)
      .catch(() => {
        setToken(null);
        setUser(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const logout = () => {
    setToken(null);
    setUser(null);
    setPage("dashboard");
    setPageHistory([]);
    setPublicPage("landing");
  };
  const navigateTo = (nextPage: string) => {
    if (page === nextPage) return;
    setPageHistory((history) => [...history, page]);
    setPage(nextPage);
  };
  const goBack = () => {
    if (pageHistory.length) {
      setPage(pageHistory[pageHistory.length - 1]);
      setPageHistory((history) => history.slice(0, -1));
    } else if (page !== "dashboard") {
      setPage("dashboard");
    }
    setMobileNav(false);
  };
  const toggleTheme = () => setTheme((current) => current === "light" ? "dark" : "light");

  const visibleNavigation = useMemo(
    () => navigation.filter((item) => user && item.roles.includes(user.role)),
    [user],
  );

  if (loading) {
    return <div className="boot-screen"><div className="brand-mark">R</div><span>Loading your workspace…</span></div>;
  }
  if (!user) {
    if (publicPage === "landing") {
      return <Landing theme={theme} onToggleTheme={toggleTheme} onLogin={() => setPublicPage("login")} onRegister={() => setPublicPage("register")} />;
    }
    return (
      <Login
        onLogin={setUser}
        initialRegistering={publicPage === "register"}
        onBack={() => setPublicPage("landing")}
        theme={theme}
        onToggleTheme={toggleTheme}
      />
    );
  }

  const currentPage = visibleNavigation.find((item) => item.key === page);
  return (
    <div className="app-shell">
      {mobileNav && <button className="mobile-backdrop" onClick={() => setMobileNav(false)} aria-label="Close menu" />}
      <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
        <a className="brand" href="#" onClick={(event) => { event.preventDefault(); navigateTo("dashboard"); setMobileNav(false); }}>
          <span className="brand-mark">R</span>
          <span>rentsoko<small>PROPERTY MANAGEMENT</small></span>
        </a>
        <div className="nav-caption">WORKSPACE</div>
        <nav className="navigation">
          {visibleNavigation.map((item) => {
            const Icon = icons[item.icon as keyof typeof icons] ?? Home;
            return (
              <button
                key={item.key}
                className={`nav-link ${page === item.key ? "active" : ""} ${item.key === "account" ? "nav-account" : ""}`}
                onClick={() => { navigateTo(item.key); setMobileNav(false); }}
              >
                <Icon size={16} strokeWidth={1.8} /><span>{item.label}</span>
                {page === item.key && <span className="nav-active-mark" />}
              </button>
            );
          })}
        </nav>
        <div className="sidebar-bottom">
          <div className="profile-avatar">{user.email.slice(0, 1).toUpperCase()}</div>
          <div className="profile-info"><strong>{user.email}</strong><span>{user.role}</span></div>
          <button className="logout-button" onClick={logout} title="Sign out" aria-label="Sign out"><LogOut size={16} /></button>
        </div>
      </aside>
      <main className="main-content">
        <header className="topbar">
          <button className="mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open menu"><Menu size={19} /></button>
          <button className="page-back" onClick={goBack} disabled={page === "dashboard" && pageHistory.length === 0} aria-label="Go back" title="Go back">
            <ArrowLeft size={15} /><span>Back</span>
          </button>
          <div className="breadcrumb">RENTAL MANAGEMENT <span>/</span> {currentPage?.label.toUpperCase() ?? "OVERVIEW"}</div>
          <div className="topbar-right"><span>{new Intl.DateTimeFormat("en-KE", { dateStyle: "medium" }).format(new Date())}</span><ThemeToggle theme={theme} onToggle={toggleTheme} /><div className="topbar-avatar">{user.email[0].toUpperCase()}</div></div>
        </header>
        <div className="page-content">
          {page === "dashboard" && <DashboardPage user={user} onNavigate={navigateTo} />}
          {resources[page] && <ResourcePage key={page} name={page} resource={resources[page]} user={user} />}
          {page === "account" && <AccountPage />}
        </div>
      </main>
    </div>
  );
}

function ThemeToggle({ theme, onToggle }: { theme: "light" | "dark"; onToggle: () => void }) {
  const isDark = theme === "dark";
  const Icon = isDark ? Sun : Moon;
  return (
    <button
      className="theme-toggle"
      type="button"
      onClick={onToggle}
      aria-label={`Switch to ${isDark ? "light" : "dark"} mode`}
      title={`Switch to ${isDark ? "light" : "dark"} mode`}
    >
      <Icon size={16} aria-hidden="true" />
      <span>{isDark ? "Light" : "Dark"}</span>
    </button>
  );
}

function Landing({ theme, onToggleTheme, onLogin, onRegister }: {
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onLogin: () => void;
  onRegister: () => void;
}) {
  return (
    <main className="landing-page">
      <header className="marketing-nav">
        <a className="brand marketing-brand" href="#top">
          <span className="brand-mark">R</span>
          <span>rentsoko<small>PROPERTY MANAGEMENT</small></span>
        </a>
        <nav className="marketing-links" aria-label="Main navigation">
          <a href="#how-it-works">How it works</a>
          <a href="#features">For your team</a>
        </nav>
        <div className="marketing-actions">
          <ThemeToggle theme={theme} onToggle={onToggleTheme} />
          <button className="landing-signin" onClick={onLogin}>Sign in</button>
          <button className="button button-primary landing-nav-cta" onClick={onRegister}>Create account <ArrowRight size={15} /></button>
        </div>
      </header>

      <section className="marketing-hero" id="top">
        <div className="marketing-hero-copy">
          <div className="marketing-kicker"><span className="kicker-dot" /> RENTAL MANAGEMENT, BUILT FOR KENYA</div>
          <h1>Rent collected.<br /><em>Everyone clear.</em></h1>
          <p>One shared place for landlords, agencies and tenants to follow properties, rent collections and the commission behind every payout.</p>
          <div className="marketing-hero-actions">
            <button className="button button-primary hero-primary" onClick={onRegister}>Set up your workspace <ArrowRight size={16} /></button>
            <button className="marketing-text-button" onClick={onLogin}>I already have an account</button>
          </div>
          <div className="marketing-points">
            <span><CircleCheck size={15} /> Commission recorded per unit</span>
            <span><CircleCheck size={15} /> Amount due to each landlord</span>
          </div>
        </div>

        <div className="portfolio-preview" aria-label="Illustrative RentSoko portfolio preview">
          <div className="preview-window-bar"><span /><span /><span /><small>ILLUSTRATIVE PORTFOLIO</small></div>
          <div className="preview-card">
            <div className="preview-top"><div><span className="preview-kicker">PORTFOLIO OVERVIEW</span><strong>Your rental snapshot</strong></div><span className="preview-avatar"><Building2 size={15} /></span></div>
            <div className="preview-stats">
              <div><span>RENT RECORDED</span><strong>KES 486,000</strong><small className="preview-positive"><ArrowUpRight size={12} /> Current month</small></div>
              <div><span>OCCUPIED UNITS</span><strong>24 <small>of 28</small></strong><small className="preview-neutral">Across your portfolio</small></div>
            </div>
            <div className="preview-divider" />
            <div className="preview-section-title"><strong>Recent rent record</strong><span>View activity <ArrowUpRight size={12} /></span></div>
            <div className="preview-payment"><span className="preview-payment-icon"><Banknote size={16} /></span><span className="preview-payment-info"><strong>Apartment 3B · Kilimani</strong><small>Collected · 12 May</small></span><span className="preview-payment-amount">KES 42,000</span></div>
            <div className="preview-breakdown"><span>Commission <strong>8%</strong><b>KES 3,360</b></span><span>Landlord payout <strong>KES 38,640</strong></span></div>
          </div>
          <div className="preview-note"><span className="floating-check"><Check size={13} /></span><span><strong>Unit agreement applied</strong><small>Commission kept with the record</small></span></div>
        </div>
      </section>

      <section className="marketing-roles" aria-label="RentSoko user roles">
        <span>ONE CONNECTED WORKSPACE</span>
        <div><Users size={17} /> Landlords</div>
        <i />
        <div><Building2 size={17} /> Agencies</div>
        <i />
        <div><UserRound size={17} /> Tenants</div>
        <i />
        <div><Shield size={17} /> System admins</div>
      </section>

      <section className="marketing-section marketing-features" id="features">
        <div className="marketing-section-heading">
          <div><div className="eyebrow">THE WHOLE RENTAL PICTURE</div><h2>Less chasing.<br />More knowing.</h2></div>
          <p>Keep every property, person and shilling connected, from the rent record to the landlord’s net amount.</p>
        </div>
        <div className="marketing-feature-grid">
          <article className="marketing-feature-card"><span className="feature-icon feature-green"><Home size={18} /></span><span className="feature-index">01 / PROPERTY</span><h3>Know what’s in your portfolio</h3><p>Keep properties, units, ownership and occupancy organised in one place.</p><ArrowUpRight className="feature-arrow" size={17} /></article>
          <article className="marketing-feature-card"><span className="feature-icon feature-gold"><Handshake size={18} /></span><span className="feature-index">02 / AGREEMENTS</span><h3>Connect agencies to the right units</h3><p>Record unit-level commissions, even when an agency manages homes for many landlords.</p><ArrowUpRight className="feature-arrow" size={17} /></article>
          <article className="marketing-feature-card"><span className="feature-icon feature-blue"><Banknote size={18} /></span><span className="feature-index">03 / COLLECTIONS</span><h3>See where the rent goes</h3><p>Track recorded collections, commission deductions and the amount due to the landlord.</p><ArrowUpRight className="feature-arrow" size={17} /></article>
        </div>
      </section>

      <section className="marketing-flow" id="how-it-works">
        <div className="flow-intro">
          <div className="eyebrow">A SIMPLE, SHARED FLOW</div>
          <h2>From the unit<br />to the payout.</h2>
          <p>Set up the relationships once. Keep rent activity easy to follow after that.</p>
          <button className="button button-primary" onClick={onRegister}>Start with your portfolio <ArrowRight size={15} /></button>
        </div>
        <div className="flow-steps">
          <article><span>01</span><div><h3>Add your people &amp; properties</h3><p>Bring landlords, agencies, tenants and rental units into the same workspace.</p></div><Home size={17} /></article>
          <article><span>02</span><div><h3>Set the unit agreement</h3><p>Connect an agency to a unit and record the commission that was agreed.</p></div><Handshake size={17} /></article>
          <article><span>03</span><div><h3>Record rent &amp; follow the split</h3><p>See the amount collected, agency commission and landlord net together.</p></div><Wallet size={17} /></article>
        </div>
      </section>

      <footer className="marketing-footer">
        <a className="brand marketing-brand" href="#top"><span className="brand-mark">R</span><span>rentsoko<small>PROPERTY MANAGEMENT</small></span></a>
        <span>Made for clearer rental records in Kenya.</span>
        <button onClick={onLogin}>Sign in <ArrowRight size={14} /></button>
      </footer>
    </main>
  );
}

function Login({ onLogin, onBack, initialRegistering, theme, onToggleTheme }: {
  onLogin: (user: User) => void;
  onBack: () => void;
  initialRegistering: boolean;
  theme: "light" | "dark";
  onToggleTheme: () => void;
}) {
  const [registering, setRegistering] = useState(initialRegistering);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [role, setRole] = useState<Exclude<UserRole, "admin">>("landlord");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [verificationCode, setVerificationCode] = useState("");
  const [otpExpiresIn, setOtpExpiresIn] = useState(600);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      if (challengeId) {
        const result = await api<{ access_token: string }>("/auth/verify-otp", {
          method: "POST",
          body: JSON.stringify({ challenge_id: challengeId, code: verificationCode }),
        });
        setToken(result.access_token);
        onLogin(await api<User>("/auth/me"));
      } else {
        const result = registering
          ? await api<{ challenge_id: string; expires_in_seconds: number }>("/auth/register", {
            method: "POST",
            body: JSON.stringify({ name, email, phone, password, role }),
          })
          : await api<{ access_token: string } | { challenge_id: string; expires_in_seconds: number }>("/auth/login", {
            method: "POST",
            body: JSON.stringify({ email, password }),
          });
        if ("access_token" in result) {
          setToken(result.access_token);
          onLogin(await api<User>("/auth/me"));
        } else {
          setChallengeId(result.challenge_id);
          setOtpExpiresIn(result.expires_in_seconds);
          setVerificationCode("");
        }
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to sign in.");
      setToken(null);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="login-layout">
      <section className="login-story">
        <a className="brand brand-light" href="#"><span className="brand-mark">R</span><span>rentsoko<small>PROPERTY MANAGEMENT</small></span></a>
        <div className="story-copy">
          <div className="eyebrow">A BETTER WAY TO MANAGE RENT</div>
          <h1>Your properties.<br /><em>In good hands.</em></h1>
          <p>One clear view of your properties, tenants, collections and landlord payouts.</p>
        </div>
        <div className="story-foot">MADE FOR KENYAN PROPERTY TEAMS <span>·</span> KES</div>
      </section>
      <section className="login-panel">
        <div className="auth-controls"><ThemeToggle theme={theme} onToggle={onToggleTheme} /></div>
        <button className="login-back" onClick={onBack}><ArrowDownLeft size={14} /> Back to home</button>
        <form className="login-box" onSubmit={submit}>
          <div className="eyebrow">{challengeId ? "TWO-STEP VERIFICATION" : registering ? "GET STARTED" : "WELCOME BACK"}</div>
          <h2>{challengeId ? "Check your email" : registering ? "Create your account" : "Sign in to RentSoko"}</h2>
          <p className="muted">{challengeId
            ? `Enter the six-digit code sent to ${email}. It expires in ${Math.max(1, Math.ceil(otpExpiresIn / 60))} minutes.`
            : registering ? "Register as a landlord, agency, or tenant." : "Enter your password to continue. Email verification may follow."}</p>
          {error && <div className="error-banner">{error}</div>}
          {challengeId ? <>
            <label>Email verification code<input value={verificationCode} onChange={(event) => setVerificationCode(event.target.value.replace(/\D/g, "").slice(0, 6))} type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required autoFocus /></label>
            <button className="button button-primary button-wide" disabled={submitting || verificationCode.length !== 6}>{submitting ? "Verifying…" : "Verify and continue"} <ArrowRight size={16} /></button>
            <p className="login-help"><button type="button" className="auth-toggle" onClick={() => { setChallengeId(null); setVerificationCode(""); setError(""); }}>Back to sign-in details</button></p>
          </> : <>
            {registering && <>
              <label>Your name or agency name<input value={name} onChange={(event) => setName(event.target.value)} autoComplete="name" required maxLength={160} /></label>
              <label>Phone number<input value={phone} onChange={(event) => setPhone(event.target.value)} type="tel" autoComplete="tel" required minLength={5} maxLength={32} placeholder="+254 7XX XXX XXX" /></label>
              <label>Registering as<select value={role} onChange={(event) => {
                const selected = event.target.value;
                if (selected === "landlord" || selected === "agency" || selected === "tenant") setRole(selected);
              }}><option value="landlord">Landlord</option><option value="agency">Agency</option><option value="tenant">Tenant</option></select></label>
            </>}
            <label>Email address<input value={email} onChange={(event) => setEmail(event.target.value)} type="email" autoComplete="username" placeholder="you@company.co.ke" required autoFocus /></label>
            <label>Password<input value={password} onChange={(event) => setPassword(event.target.value)} type="password" autoComplete={registering ? "new-password" : "current-password"} placeholder={registering ? "At least 10 characters" : "Enter your password"} minLength={registering ? 10 : undefined} required /></label>
            <button className="button button-primary button-wide" disabled={submitting}>{submitting ? registering ? "Creating account…" : "Checking password…" : registering ? "Create account" : "Continue"} <ArrowRight size={16} /></button>
            <p className="login-help">{registering ? "Already registered?" : "New to RentSoko?"} <button type="button" className="auth-toggle" onClick={() => { setError(""); setRegistering((current) => !current); }}>{registering ? "Sign in" : "Create an account"}</button></p>
          </>}
        </form>
        <div className="login-copyright">© 2026 RentSoko · Rental management, made clearer.</div>
      </section>
    </main>
  );
}

function DashboardPage({ user, onNavigate }: { user: User; onNavigate: (page: string) => void }) {
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [units, setUnits] = useState<Row[]>([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const [stats, unitRows] = await Promise.all([
        api<Dashboard>("/dashboard"),
        api<Row[]>("/directory/units"),
      ]);
      setDashboard(stats);
      setUnits(unitRows);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load dashboard.");
    }
  }, []);

  useEffect(() => { void load(); }, [load]);
  const title = user.role === "tenant" ? "Welcome home." : "Good to see you.";
  const recent = dashboard?.recent_payments ?? [];
  const paymentSummary = Array.isArray(dashboard?.payment_summary) ? dashboard.payment_summary : null;

  return (
    <>
      <div className="page-heading">
        <div><div className="eyebrow">YOUR RENTAL BUSINESS</div><h1>{title}</h1><p className="muted">Here’s a snapshot of your rental activity.</p></div>
        {user.role === "agency" && <button className="button button-primary" onClick={() => onNavigate("payments")}><Plus size={15} /> Record payment</button>}
      </div>
      {error && <div className="error-banner">{error}</div>}
      <div className="stat-grid">
        <Stat icon={<Home size={17} />} label="PROPERTIES" value={dashboard?.properties ?? "—"} note="In your portfolio" tone="green" />
        <Stat icon={<Grid2X2 size={17} />} label="RENTAL UNITS" value={dashboard?.units ?? "—"} note="Tracked in the system" tone="gold" />
        <Stat icon={<Users size={17} />} label={user.role === "tenant" ? "ACTIVE LEASES" : "ACTIVE TENANTS"} value={dashboard?.active_tenants ?? "—"} note="With active leases" tone="blue" />
        <Stat icon={<Wallet size={17} />} label={user.role === "landlord" ? "LANDLORD NET" : user.role === "tenant" ? "RENT PAID" : "RENT COLLECTED"} value={`KES ${money(dashboard?.rent_collected)}`} note={user.role === "landlord" ? "After agency commissions" : "Recorded to date"} tone="violet" />
      </div>
      {(user.role === "admin" || user.role === "agency") && (
        <div className="welcome-strip">
          <span className="welcome-icon"><Bell size={16} /></span>
          <div><strong>{user.role === "admin" ? "Welcome to your control room" : "Collections, made easier"}</strong><p>{user.role === "admin" ? "Add landlords and agencies, then connect rental units with management agreements." : "Record rent received and RentSoko calculates commission and the landlord’s net amount."}</p></div>
          <button className="text-link" onClick={() => onNavigate(user.role === "admin" ? "landlords" : "payments")}>{user.role === "admin" ? "Set up portfolio" : "Record rent"} <ArrowRight size={14} /></button>
        </div>
      )}
      <SectionHeading title={user.role === "tenant" ? "Your rental" : "Rental units"} subtitle={user.role === "tenant" ? "Your current home and lease details." : "Units available in your portfolio."} />
      <div className="table-card">
        {units.length ? (
          <div className="table-scroll"><table><thead><tr>
            <th>PROPERTY</th><th>UNIT</th>{user.role !== "landlord" && user.role !== "tenant" && <th>LANDLORD</th>}
            <th>TENANT</th><th>AGENCY</th><th className="align-right">MONTHLY RENT</th><th>STATUS</th>
          </tr></thead><tbody>{units.map((unit) => <tr key={unit.id}>
            <td><strong>{String(unit.property_name)}</strong></td><td>{String(unit.unit_number)}</td>
            {user.role !== "landlord" && user.role !== "tenant" && <td>{String(unit.landlord_name)}</td>}
            <td>{String(unit.tenant_name ?? "—")}</td><td>{String(unit.agency_name ?? "Direct")}</td>
            <td className="align-right">KES {money(unit.rent_amount)}</td><td><Status value={unit.status} /></td>
          </tr>)}</tbody></table></div>
        ) : <Empty icon={<Home size={18} />} title="No rental units yet" description="Units linked to your account will appear here." />}
      </div>
      {user.role === "admin" ? (
        <>
          <SectionHeading title="Payment summary" subtitle="System-wide totals by payment status. Individual payment records are restricted." />
          <div className="table-card">
            {dashboard && paymentSummary ? (
              <div className="table-scroll"><table><thead><tr><th>STATUS</th><th className="align-right">PAYMENTS</th><th className="align-right">AMOUNT RECORDED</th></tr></thead>
                <tbody>{paymentSummary.map((summary) => <tr key={summary.status}><td><Status value={summary.status} /></td><td className="align-right">{summary.count}</td><td className="align-right">KES {money(summary.amount)}</td></tr>)}</tbody>
              </table></div>
            ) : dashboard ? (
              <div className="error-banner">Payment summary is unavailable. Restart the backend server, then refresh this page.</div>
            ) : <div className="table-loading">Loading payment summary…</div>}
          </div>
        </>
      ) : (
        <>
          <SectionHeading title="Recent rent activity" subtitle="Latest payment records in your portfolio." action={user.role === "agency" ? <button className="text-link" onClick={() => onNavigate("payments")}>View payments <ArrowRight size={14} /></button> : undefined} />
          <div className="table-card">
            {recent.length ? (
              <div className="table-scroll"><table><thead><tr><th>TENANT</th><th>PROPERTY / UNIT</th><th>AGENCY</th><th className="align-right">AMOUNT</th><th className="align-right">COMMISSION</th><th className="align-right">LANDLORD NET</th><th>DATE</th><th>STATUS</th></tr></thead>
                <tbody>{recent.map((payment) => <tr key={payment.id}><td><strong>{String(payment.tenant_name)}</strong></td><td>{String(payment.property_name)} <span className="subtle">· {String(payment.unit_number)}</span></td><td>{String(payment.agency_name)}</td><td className="align-right">KES {money(payment.amount)}</td><td className="align-right">KES {money(payment.commission_amount)}</td><td className="align-right"><strong>KES {money(payment.landlord_amount)}</strong></td><td>{displayDate(payment.paid_at)}</td><td><Status value={payment.remitted_at ? "remitted" : payment.status} /></td></tr>)}</tbody>
              </table></div>
            ) : <Empty icon={<ArrowDownLeft size={18} />} title="No rent activity yet" description="Payment records will appear here once rent is collected." />}
          </div>
        </>
      )}
    </>
  );
}

function Stat({ icon, label, value, note, tone }: { icon: React.ReactNode; label: string; value: React.ReactNode; note: string; tone: string }) {
  return <article className="stat-card"><div className="stat-top"><span className={`stat-icon ${tone}`}>{icon}</span><span className="stat-label">{label}</span></div><div className="stat-value">{value}</div><div className="stat-note">{note}</div></article>;
}

function SectionHeading({ title, subtitle, action }: { title: string; subtitle: string; action?: React.ReactNode }) {
  return <div className="section-heading"><div><h2>{title}</h2><p className="muted">{subtitle}</p></div>{action}</div>;
}

function Empty({ icon, title, description }: { icon: React.ReactNode; title: string; description: string }) {
  return <div className="empty-state"><span className="empty-icon">{icon}</span><strong>{title}</strong><p>{description}</p></div>;
}

function Status({ value }: { value: unknown }) {
  const text = String(value ?? "unknown").replace(/_/g, " ");
  const tone = ["occupied", "active", "completed", "remitted"].includes(text) ? "paid" : ["pending", "vacant", "maintenance"].includes(text) ? "pending" : text === "failed" || text === "reversed" ? "failed" : "neutral";
  return <span className={`status-pill ${tone}`}>{text}</span>;
}

function ResourcePage({ name, resource, user }: { name: string; resource: Resource; user: User }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [options, setOptions] = useState<Record<string, Row[]>>({});
  const [editing, setEditing] = useState<Row | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const canCreate = resource.createRoles.includes(user.role);
  const canEdit = (user.role === "admin" && name !== "payments")
    || (user.role === "landlord" && (name === "properties" || name === "units"));

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const list = await api<Row[]>(`/directory/${name}`);
      setRows(list);
      const optionNames = [...new Set(resource.fields.map((field) => field.resource).filter((value): value is string => Boolean(value)))];
      if (canCreate && optionNames.length) {
        const values = await Promise.all(optionNames.map(async (resourceName) => [resourceName, await api<Row[]>(`/directory/${resourceName}`)] as const));
        setOptions(Object.fromEntries(values));
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load records.");
    } finally {
      setLoading(false);
    }
  }, [name, resource, canCreate]);

  useEffect(() => { void load(); }, [load]);

  const save = async (data: Record<string, unknown>) => {
    try {
      if (editing) {
        await api(`/directory/${name}/${editing.id}`, { method: "PATCH", body: JSON.stringify(data) });
        setNotice(`${resource.singular} updated.`);
      } else {
        await api(`/directory/${name}`, { method: "POST", body: JSON.stringify(data) });
        setNotice(`${resource.singular} added.`);
      }
      setShowForm(false);
      setEditing(null);
      await load();
    } catch (reason) {
      throw reason instanceof Error ? reason : new Error("Could not save this record.");
    }
  };

  const remove = async (row: Row) => {
    if (!window.confirm(`Delete this ${resource.singular}? This cannot be undone.`)) return;
    setNotice("");
    try {
      await api(`/directory/${name}/${row.id}`, { method: "DELETE" });
      setNotice(`${resource.singular} deleted.`);
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not delete record.");
    }
  };

  const remit = async (row: Row) => {
    setError("");
    try {
      await api(`/payments/${row.id}/remittance`, { method: "PATCH" });
      setNotice("Landlord remittance marked as sent.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update remittance.");
    }
  };

  const beginEdit = (row: Row) => {
    setEditing(row);
    setShowForm(true);
  };

  return (
    <>
      <div className="page-heading">
        <div><div className="eyebrow">PORTFOLIO MANAGEMENT</div><h1>{resource.title}</h1><p className="muted">{resource.description}</p></div>
        {canCreate && <button className="button button-primary" onClick={() => { setEditing(null); setShowForm(true); }}><Plus size={15} /> Add {resource.singular}</button>}
      </div>
      {error && <div className="error-banner"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error"><X size={15} /></button></div>}
      {notice && <div className="success-banner"><Check size={15} />{notice}<button onClick={() => setNotice("")} aria-label="Dismiss message"><X size={15} /></button></div>}
      <div className="section-heading compact"><div><h2>{resource.title} list</h2><p className="muted">{loading ? "Loading…" : `${rows.length} record${rows.length === 1 ? "" : "s"}`}</p></div></div>
      <div className="table-card">
        {loading ? <div className="table-loading">Loading your records…</div> : rows.length ? (
          <div className="table-scroll"><table><thead><tr>{resource.columns.map((column) => <th key={column.key} className={column.money ? "align-right" : ""}>{column.label}</th>)}{(canEdit || (name === "payments" && user.role === "agency")) && <th>ACTIONS</th>}</tr></thead>
            <tbody>{rows.map((row) => <tr key={row.id}>{resource.columns.map((column) => <td key={column.key} className={column.money ? "align-right" : ""}>{column.money ? `KES ${money(row[column.key])}` : column.date ? displayDate(row[column.key]) : column.status ? <Status value={column.key === "status" ? row[column.key] : row.remitted_at ? "remitted" : row.status} /> : column.key === "commission_rate" ? `${money(row[column.key])}%` : row[column.key] == null || row[column.key] === "" ? "—" : String(row[column.key])}</td>)}
              {(canEdit || (name === "payments" && user.role === "agency")) && <td className="row-actions">{canEdit && <><button className="table-action" onClick={() => beginEdit(row)}>Edit</button><button className="table-action danger" onClick={() => void remove(row)}>Delete</button></>}{name === "payments" && !row.remitted_at && row.status === "completed" && <button className="table-action" onClick={() => void remit(row)}>Mark remitted</button>}{name === "payments" && Boolean(row.remitted_at) && <Status value="remitted" />}</td>}
            </tr>)}</tbody>
          </table></div>
        ) : <Empty icon={<Receipt size={18} />} title={`No ${resource.title.toLowerCase()} yet`} description={canCreate ? `Use the button above to add your first ${resource.singular}.` : "Records connected to your account will appear here."} />}
      </div>
      {showForm && <RecordForm resource={resource} role={user.role} rows={options} initial={editing} onClose={() => { setShowForm(false); setEditing(null); }} onSave={save} />}
    </>
  );
}

function RecordForm({ resource, role, rows, initial, onClose, onSave }: {
  resource: Resource;
  role: UserRole;
  rows: Record<string, Row[]>;
  initial: Row | null;
  onClose: () => void;
  onSave: (data: Record<string, unknown>) => Promise<void>;
}) {
  const [values, setValues] = useState<Record<string, string>>(() => {
    if (!initial) return {};
    return Object.fromEntries(resource.fields.map((field) => {
      const raw = initial[field.name];
      return [field.name, raw == null ? "" : field.type === "datetime-local" ? new Date(String(raw)).toISOString().slice(0, 16) : String(raw)];
    }));
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const fields = resource.fields.filter((field) =>
    (!initial || field.editable)
    && !(role === "landlord" && resource === resources.properties && field.name === "landlord_id"),
  );

  const update = (key: string, value: string) => setValues((current) => ({ ...current, [key]: value }));

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    const data: Record<string, unknown> = {};
    for (const field of fields) {
      const raw = values[field.name] ?? "";
      if (field.required && !raw) {
        setError(`${field.label} is required.`);
        return;
      }
      if (!raw) {
        if (field.name === "end_date" || field.name === "reference") data[field.name] = null;
        continue;
      }
      if (field.type === "number") data[field.name] = Number(raw);
      else if (field.type === "datetime-local") data[field.name] = new Date(raw).toISOString();
      else data[field.name] = raw;
    }
    setSaving(true);
    try { await onSave(data); }
    catch (reason) { setError(reason instanceof Error ? reason.message : "Could not save this record."); }
    finally { setSaving(false); }
  }

  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="record-modal" role="dialog" aria-modal="true" aria-labelledby="record-title">
        <div className="modal-heading"><div><div className="eyebrow">{initial ? "UPDATE RECORD" : "NEW RECORD"}</div><h2 id="record-title">{initial ? `Edit ${resource.singular}` : `Add ${resource.singular}`}</h2></div><button className="icon-button" onClick={onClose} aria-label="Close"><X size={18} /></button></div>
        {error && <div className="error-banner">{error}</div>}
        <form className="record-form" onSubmit={submit}>
          {fields.map((field) => (
            <label key={field.name}>{field.label}{field.required && <span className="required"> *</span>}
              {field.type === "select" ? <select required={field.required} value={values[field.name] ?? ""} onChange={(event) => update(field.name, event.target.value)}>
                <option value="">Select {field.label.toLowerCase()}</option>
                {field.options?.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                {field.resource && (rows[field.resource] ?? []).map((option) => <option key={option.id} value={option.id}>{option.name ? `${option.name}${option.unit_number ? ` · ${option.unit_number}` : ""}` : `${option.property_name ?? ""} · ${option.unit_number ?? option.id}`}</option>)}
              </select> : <input
                type={field.type ?? "text"} value={values[field.name] ?? ""}
                onChange={(event) => update(field.name, event.target.value)}
                required={field.required} min={field.min} max={field.max} step={field.step}
                minLength={field.type === "password" ? 10 : undefined}
                autoComplete={field.type === "password" ? "new-password" : undefined}
              />}
            </label>
          ))}
          {resource === resources.payments && !initial && <div className="form-note">The active management agreement on the payment date determines the commission. This records a payment already received; M-Pesa checkout integration can be added separately.</div>}
          <div className="modal-actions"><button type="button" className="button button-quiet" onClick={onClose}>Cancel</button><button className="button button-primary" disabled={saving}>{saving ? "Saving…" : initial ? "Save changes" : `Save ${resource.singular}`} <ArrowRight size={15} /></button></div>
        </form>
      </section>
    </div>
  );
}

function AccountPage() {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setMessage(""); setError(""); setSaving(true);
    try {
      await api("/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) });
      setMessage("Your password has been updated.");
      setCurrentPassword(""); setNewPassword("");
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Could not update password."); }
    finally { setSaving(false); }
  }
  return (
    <>
      <div className="page-heading"><div><div className="eyebrow">ACCOUNT SECURITY</div><h1>Change password</h1><p className="muted">Choose a strong password that you don't use elsewhere.</p></div></div>
      {message && <div className="success-banner"><Check size={15} />{message}</div>}
      {error && <div className="error-banner">{error}</div>}
      <section className="form-card password-card"><div className="card-heading"><div className="card-icon"><Shield size={16} /></div><div><h2>Update your sign-in details</h2><p>Your current password is needed to confirm this change.</p></div></div>
        <form className="record-form" onSubmit={submit}>
          <label>Current password<input type="password" required autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} /></label>
          <label>New password<input type="password" required minLength={10} autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /></label>
          <button className="button button-primary" disabled={saving}>{saving ? "Updating…" : "Update password"} <ArrowRight size={15} /></button>
        </form>
      </section>
    </>
  );
}

export default App;
