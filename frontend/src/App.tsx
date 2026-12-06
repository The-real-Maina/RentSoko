import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowDownLeft, ArrowLeft, ArrowRight, ArrowUpRight, Banknote, Bell, Building2, Check,
  CircleCheck, FileText, Grid2X2, Handshake, Home, LogOut, Menu, Moon, Plus, Receipt,
  Shield, Sun, UserRound, Users, Wallet, Wrench, X,
} from "lucide-react";
import { api, Dashboard, getToken, Row, setToken, User, UserRole } from "./api";
import { Field, navigation, Resource, resources } from "./resources";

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
  tool: Wrench,
  bell: Bell,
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

function displayDateTime(value: unknown) {
  if (!value) return "—";
  const parsed = new Date(String(value));
  if (Number.isNaN(parsed.getTime())) return String(value);
  return parsed.toLocaleString("en-KE", { dateStyle: "medium", timeStyle: "short" });
}

function escapeHtml(value: unknown) {
  const entities: Record<string, string> = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  };
  return String(value ?? "—").replace(/[&<>"']/g, (character) => entities[character] ?? character);
}

function printDocument(title: string, rows: { label: string; value: unknown }[]) {
  const printWindow = window.open("", "_blank");
  if (!printWindow) {
    window.alert("Allow pop-ups to print or save this document.");
    return;
  }
  printWindow.opener = null;
  const details = rows.map(({ label, value }) =>
    `<div class="row"><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`,
  ).join("");
  printWindow.document.open();
  printWindow.document.write(`<!doctype html><html><head><title>${escapeHtml(title)}</title><meta charset="utf-8"><style>
    body{font:16px Arial,sans-serif;color:#17221e;max-width:680px;margin:48px auto;padding:0 24px}
    h1{font-size:26px;margin:0 0 8px}p{color:#66736d;margin:0 0 28px}.row{display:flex;justify-content:space-between;gap:24px;padding:14px 0;border-bottom:1px solid #e4e9e6}
    .row span{color:#66736d}.row strong{text-align:right;white-space:pre-wrap}button{margin-top:28px;padding:10px 18px}
    @media print{button{display:none}body{margin:0 auto}}
  </style></head><body><h1>${escapeHtml(title)}</h1><p>RentSoko rental portal</p>${details}<button onclick="window.print()">Print / Save as PDF</button></body></html>`);
  printWindow.document.close();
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
          <div className="topbar-right"><span>{new Intl.DateTimeFormat("en-KE", { dateStyle: "medium" }).format(new Date())}</span><NotificationBell onNavigate={navigateTo} /><ThemeToggle theme={theme} onToggle={toggleTheme} /><div className="topbar-avatar">{user.email[0].toUpperCase()}</div></div>
        </header>
        <div className="page-content">
          {page === "dashboard" && <DashboardPage user={user} onNavigate={navigateTo} />}
          {currentPage && resources[currentPage.key] && (
            <ResourcePage
              key={currentPage.key}
              name={currentPage.key}
              resource={resources[currentPage.key]}
              user={user}
            />
          )}
          {page === "landlord-statements" && <LandlordStatementsPage />}
          {page === "account" && <AccountPage />}
        </div>
      </main>
    </div>
  );
}

type LandlordStatement = {
  year: number;
  month: number;
  period_start: string;
  period_end: string;
  gross_collected: number;
  agency_commission: number;
  landlord_income: number;
  maintenance_expenses: number;
  net_after_maintenance: number;
  payments: Row[];
  expenses: Row[];
};

function LandlordStatementsPage() {
  const today = new Date();
  const [year, setYear] = useState(today.getFullYear());
  const [month, setMonth] = useState(today.getMonth() + 1);
  const [statement, setStatement] = useState<LandlordStatement | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    api<LandlordStatement>(`/landlord-statements?year=${year}&month=${month}`)
      .then((result) => { if (active) setStatement(result); })
      .catch((reason) => {
        if (active) setError(reason instanceof Error ? reason.message : "Could not load this statement.");
      })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [year, month]);

  const printStatement = () => {
    if (!statement) return;
    const detailRows = [
      ...statement.payments.map((payment) => ({
        label: `Rent · ${displayDate(payment.paid_at)} · ${payment.tenant_name} · ${payment.property_name} / ${payment.unit_number}`,
        value: `Gross KES ${money(payment.amount)} · Commission KES ${money(payment.commission_amount)} · Landlord KES ${money(payment.landlord_amount)}`,
      })),
      ...statement.expenses.map((expense) => ({
        label: `Maintenance · ${displayDate(expense.resolved_at)} · ${expense.property_name} / ${expense.unit_number} · ${expense.subject}`,
        value: `KES ${money(expense.actual_cost)} (${expense.responsibility})`,
      })),
    ];
    printDocument(`Landlord statement · ${statement.year}-${String(statement.month).padStart(2, "0")}`, [
      { label: "Period", value: `${displayDate(statement.period_start)} – ${displayDate(statement.period_end)}` },
      { label: "Gross rent collected", value: `KES ${money(statement.gross_collected)}` },
      { label: "Agency commission", value: `KES ${money(statement.agency_commission)}` },
      { label: "Landlord income", value: `KES ${money(statement.landlord_income)}` },
      { label: "Maintenance expenses", value: `KES ${money(statement.maintenance_expenses)}` },
      { label: "Net after maintenance", value: `KES ${money(statement.net_after_maintenance)}` },
      ...detailRows,
    ]);
  };

  return (
    <>
      <div className="page-heading">
        <div><div className="eyebrow">LANDLORD FINANCIALS</div><h1>Monthly statements</h1><p className="muted">Rent, agency commission and approved landlord maintenance costs for your properties.</p></div>
        <button className="button button-primary" onClick={printStatement} disabled={!statement || loading}><FileText size={15} /> Print / Save PDF</button>
      </div>
      <div className="statement-filters">
        <label>Month<select value={month} onChange={(event) => setMonth(Number(event.target.value))}>
          {Array.from({ length: 12 }, (_, index) => <option key={index + 1} value={index + 1}>{new Date(2020, index, 1).toLocaleString("en", { month: "long" })}</option>)}
        </select></label>
        <label>Year<select value={year} onChange={(event) => setYear(Number(event.target.value))}>
          {Array.from({ length: 7 }, (_, index) => today.getFullYear() - index).map((value) => <option key={value} value={value}>{value}</option>)}
        </select></label>
      </div>
      {error && <div className="error-banner">{error}</div>}
      {loading ? <div className="table-loading">Loading statement…</div> : statement && <>
        <div className="stat-grid statement-stat-grid">
          <Stat icon={<Banknote size={17} />} label="GROSS RENT" value={`KES ${money(statement.gross_collected)}`} note="Completed payments" tone="green" />
          <Stat icon={<ArrowUpRight size={17} />} label="AGENCY COMMISSION" value={`KES ${money(statement.agency_commission)}`} note="Deducted from rent" tone="gold" />
          <Stat icon={<Wallet size={17} />} label="LANDLORD INCOME" value={`KES ${money(statement.landlord_income)}`} note="After commission" tone="blue" />
          <Stat icon={<Wrench size={17} />} label="MAINTENANCE" value={`KES ${money(statement.maintenance_expenses)}`} note="Resolved owner / shared costs" tone="violet" />
          <Stat icon={<Wallet size={17} />} label="NET AFTER MAINTENANCE" value={`KES ${money(statement.net_after_maintenance)}`} note="Landlord income less recorded costs" tone="green" />
        </div>
        <section>
          <div className="section-heading"><div><h2>Rent collected</h2><p className="muted">{statement.payments.length} completed payment{statement.payments.length === 1 ? "" : "s"} · {displayDate(statement.period_start)} to {displayDate(statement.period_end)}</p></div></div>
          <div className="table-card"><div className="table-scroll"><table><thead><tr><th>DATE</th><th>TENANT</th><th>PROPERTY / UNIT</th><th className="align-right">GROSS</th><th className="align-right">COMMISSION</th><th className="align-right">LANDLORD NET</th></tr></thead>
            <tbody>{statement.payments.map((payment) => <tr key={payment.id}><td>{displayDate(payment.paid_at)}</td><td>{String(payment.tenant_name)}</td><td>{String(payment.property_name)} / {String(payment.unit_number)}</td><td className="align-right">KES {money(payment.amount)}</td><td className="align-right">KES {money(payment.commission_amount)}</td><td className="align-right">KES {money(payment.landlord_amount)}</td></tr>)}
              {!statement.payments.length && <tr><td colSpan={6}>No completed rent payments for this month.</td></tr>}</tbody>
          </table></div></div>
        </section>
        <section>
          <div className="section-heading"><div><h2>Maintenance expenses</h2><p className="muted">Final recorded landlord share for resolved landlord-funded or shared repairs.</p></div></div>
          <div className="table-card"><div className="table-scroll"><table><thead><tr><th>RESOLVED</th><th>PROPERTY / UNIT</th><th>ISSUE</th><th>RESPONSIBILITY</th><th className="align-right">LANDLORD COST</th></tr></thead>
            <tbody>{statement.expenses.map((expense) => <tr key={expense.id}><td>{displayDate(expense.resolved_at)}</td><td>{String(expense.property_name)} / {String(expense.unit_number)}</td><td>{String(expense.subject)}</td><td>{String(expense.responsibility)}</td><td className="align-right">KES {money(expense.actual_cost)}</td></tr>)}
              {!statement.expenses.length && <tr><td colSpan={5}>No resolved maintenance costs for this month.</td></tr>}</tbody>
          </table></div></div>
        </section>
      </>}
    </>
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
  const [role, setRole] = useState<Exclude<UserRole, "admin"> | "">("");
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
              <label>Registering as<select value={role} required onChange={(event) => {
                const selected = event.target.value;
                if (selected === "landlord" || selected === "agency" || selected === "tenant") setRole(selected);
              }}>
                <option value="" disabled>Choose your role</option>
                <option value="landlord">Landlord (property owner)</option>
                <option value="agency">Agency (property manager)</option>
                <option value="tenant">Tenant (renter)</option>
              </select></label>
            </>}
            <label>Email address<input value={email} onChange={(event) => setEmail(event.target.value)} type="email" autoComplete="username" placeholder="you@company.co.ke" required autoFocus /></label>
            <label>Password<input value={password} onChange={(event) => setPassword(event.target.value)} type="password" autoComplete={registering ? "new-password" : "current-password"} placeholder={registering ? "At least 8 characters" : "Enter your password"} minLength={registering ? 8 : undefined} required /></label>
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
        {user.role === "tenant" && <button className="button button-primary" onClick={() => onNavigate("payments")}><Plus size={15} /> Pay rent</button>}
      </div>
      {error && <div className="error-banner">{error}</div>}
      <div className="stat-grid">
        <Stat icon={<Home size={17} />} label="PROPERTIES" value={dashboard?.properties ?? "—"} note="In your portfolio" tone="green" />
        <Stat icon={<Grid2X2 size={17} />} label="RENTAL UNITS" value={dashboard?.units ?? "—"} note="Tracked in the system" tone="gold" />
        <Stat icon={<Users size={17} />} label={user.role === "tenant" ? "ACTIVE LEASES" : "ACTIVE TENANTS"} value={dashboard?.active_tenants ?? "—"} note="With active leases" tone="blue" />
        <Stat icon={<Wallet size={17} />} label={user.role === "landlord" ? "LANDLORD NET" : user.role === "tenant" ? "RENT PAID" : "RENT COLLECTED"} value={`KES ${money(dashboard?.rent_collected)}`} note={user.role === "landlord" ? "After agency commissions" : "Recorded to date"} tone="violet" />
      </div>
      {user.role === "tenant" && (
        <section className="tenant-rent-section">
          <SectionHeading title="Rent balance" subtitle="Confirmed payments are applied to the oldest due month first. Pending payments are not counted." />
          {dashboard?.tenant_rent_accounts.length ? (
            <div className="tenant-rent-grid">{dashboard.tenant_rent_accounts.map((account) => (
              <article className="tenant-rent-card" key={account.lease_id}>
                <div className="tenant-rent-card-head">
                  <div><strong>{account.property_name} · {account.unit_number}</strong><span>Monthly rent: KES {money(account.monthly_rent)}</span></div>
                  <Status value={account.status} />
                </div>
                <div className="tenant-rent-values">
                  <div><span>Charges to date</span><strong>KES {money(account.charges_to_date)}</strong></div>
                  <div><span>Paid to date</span><strong>KES {money(account.paid_to_date)}</strong></div>
                  <div><span>Balance</span><strong>KES {money(account.balance)}</strong></div>
                  {account.credit > 0 && <div><span>Credit</span><strong>KES {money(account.credit)}</strong></div>}
                </div>
                <div className="tenant-rent-card-foot">
                  <span>{account.balance > 0 ? account.status === "overdue" ? "Outstanding since" : "Due date" : "Next due"}: {displayDate(account.rent_due_date)}</span>
                  <button className="button button-primary" onClick={() => onNavigate("payments")}>Pay rent</button>
                </div>
              </article>
            ))}</div>
          ) : dashboard ? <Empty icon={<Home size={18} />} title="No current lease" description="Your rent schedule will appear here once your active lease is linked to your account." /> : <div className="table-loading">Loading your rent balance…</div>}
        </section>
      )}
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
          <SectionHeading title="Recent rent activity" subtitle={user.role === "tenant" ? "Recent payment activity for your lease." : "Latest payment records in your portfolio."} action={user.role === "agency" ? <button className="text-link" onClick={() => onNavigate("payments")}>View payments <ArrowRight size={14} /></button> : undefined} />
          <div className="table-card">
            {recent.length ? (
              <div className="table-scroll"><table><thead><tr><th>TENANT</th><th>PROPERTY / UNIT</th><th>AGENCY</th><th className="align-right">AMOUNT</th>{user.role !== "tenant" && <><th className="align-right">COMMISSION</th><th className="align-right">LANDLORD NET</th></>}<th>DATE</th><th>STATUS</th></tr></thead>
                <tbody>{recent.map((payment) => <tr key={payment.id}><td><strong>{String(payment.tenant_name)}</strong></td><td>{String(payment.property_name)} <span className="subtle">· {String(payment.unit_number)}</span></td><td>{String(payment.agency_name)}</td><td className="align-right">KES {money(payment.amount)}</td>{user.role !== "tenant" && <><td className="align-right">KES {money(payment.commission_amount)}</td><td className="align-right"><strong>KES {money(payment.landlord_amount)}</strong></td></>}<td>{displayDate(payment.paid_at)}</td><td><Status value={payment.remitted_at ? "remitted" : payment.status} /></td></tr>)}</tbody>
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
  const tone = ["occupied", "active", "completed", "remitted", "paid", "resolved", "accepted"].includes(text) ? "paid" : ["pending", "pending agency", "pending landlord", "vacant", "maintenance", "upcoming", "in progress", "submitted"].includes(text) ? "pending" : ["failed", "reversed", "declined", "overdue", "closed"].includes(text) ? "failed" : "neutral";
  return <span className={`status-pill ${tone}`}>{text}</span>;
}

type PortalNotification = {
  id: string;
  title: string;
  message: string;
  resource_type: string;
  resource_id: string;
  read_at: string | null;
  created_at: string;
};

function NotificationBell({ onNavigate }: { onNavigate: (page: string) => void }) {
  const [notifications, setNotifications] = useState<PortalNotification[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const unreadCount = notifications.filter((item) => !item.read_at).length;

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setNotifications(await api<PortalNotification[]>("/notifications"));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load notifications.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const openNotification = async (item: PortalNotification) => {
    if (!item.read_at) {
      try {
        await api(`/notifications/${item.id}/read`, { method: "PATCH" });
        setNotifications((current) => current.map((notice) => notice.id === item.id
          ? { ...notice, read_at: new Date().toISOString() }
          : notice));
      } catch (reason) {
        setError(reason instanceof Error ? reason.message : "Could not mark notification as read.");
        return;
      }
    }
    setOpen(false);
    if (["payments", "leases", "tenant-notices", "tenant-requests"].includes(item.resource_type)) {
      onNavigate(item.resource_type);
    }
  };

  return (
    <div className="notification-control">
      <button className="notification-button" aria-label="Notifications" aria-expanded={open} onClick={() => {
        const next = !open;
        setOpen(next);
        if (next) void load();
      }}>
        <Bell size={17} />{unreadCount > 0 && <span className="notification-count">{unreadCount > 9 ? "9+" : unreadCount}</span>}
      </button>
      {open && <div className="notification-menu">
        <div className="notification-menu-head"><strong>Notifications</strong><button className="table-action" onClick={() => void load()}>Refresh</button></div>
        {error && <div className="notification-error">{error}</div>}
        {loading ? <div className="notification-empty">Loading…</div> : notifications.length ? notifications.map((item) => (
          <button key={item.id} className={`notification-item ${item.read_at ? "" : "unread"}`} onClick={() => void openNotification(item)}>
            <strong>{item.title}</strong><span>{item.message}</span><small>{displayDate(item.created_at)}</small>
          </button>
        )) : <div className="notification-empty">You’re all caught up.</div>}
      </div>}
    </div>
  );
}

function ResourcePage({ name, resource, user }: { name: string; resource: Resource; user: User }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [options, setOptions] = useState<Record<string, Row[]>>({});
  const [editing, setEditing] = useState<Row | null>(null);
  const [agreementProposal, setAgreementProposal] = useState<Row | null>(null);
  const [triageRequest, setTriageRequest] = useState<Row | null>(null);
  const [workOrderRequest, setWorkOrderRequest] = useState<{
    request: Row;
    stage: "schedule" | "complete";
  } | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const canCreate = resource.createRoles.includes(user.role);
  const visibleColumns = name === "payments" && user.role === "tenant"
    ? resource.columns.filter((column) => !["commission_amount", "landlord_amount"].includes(column.key))
    : resource.columns;
  const canEdit = (user.role === "admin" && !["payments", "inspections", "activity-logs"].includes(name))
    || (user.role === "landlord" && (name === "properties" || name === "units"));
  const hasAgreementActions = name === "agreements" && rows.some((row) =>
    (user.role === "agency" && row.status === "pending_agency")
    || (user.role === "landlord" && row.status === "pending_landlord"),
  );
  const showActions = canEdit
    || (name === "payments" && user.role === "agency")
    || (user.role === "tenant" && ["payments", "leases"].includes(name))
    || (name === "tenant-requests" && ["agency", "landlord"].includes(user.role))
    || hasAgreementActions;

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const list = await api<Row[]>(`/directory/${name}`);
      setRows(list);
      const optionNames = [...new Set(resource.fields.map((field) => field.resource).filter((value): value is string => Boolean(value)))];
      if (canCreate && optionNames.length) {
        const values = await Promise.all(optionNames.map(async (resourceName) => {
          const records = await api<Row[]>(`/directory/${resourceName}`);
          const now = new Date();
          const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
          return [resourceName, resourceName === "leases" && (
            user.role === "tenant" || name === "tenant-notices"
          )
          ? records.filter((row) => row.status === "active"
                && String(row.start_date) <= today
              && (!row.end_date || String(row.end_date) >= today))
            : records] as const;
        }));
        setOptions(Object.fromEntries(values));
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load records.");
    } finally {
      setLoading(false);
    }
  }, [name, resource, canCreate, user.role]);

  useEffect(() => { void load(); }, [load]);

  const save = async (data: Record<string, unknown>) => {
    try {
      if (editing) {
        await api(`/directory/${name}/${editing.id}`, { method: "PATCH", body: JSON.stringify(data) });
        setNotice(`${resource.singular} updated.`);
      } else {
        const created = await api<Row>(`/directory/${name}`, { method: "POST", body: JSON.stringify(data) });
        setNotice(name === "payments" && user.role === "tenant"
          ? created.provider === "daraja"
            ? "M-Pesa prompt sent to your phone. The payment will update after Safaricom confirms it."
            : "Payment submitted. It will show as completed after your agency confirms receipt."
          : name === "tenant-requests"
            ? "Request sent to your property manager."
          : `${resource.singular} added.`);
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

  const confirmPayment = async (row: Row) => {
    setError("");
    try {
      await api(`/payments/${row.id}/confirm`, { method: "PATCH" });
      setNotice("Tenant payment confirmed.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not confirm payment.");
    }
  };

  const respondToTenantRequest = async (row: Row, nextStatus: string) => {
    const response = window.prompt("Add a response for the tenant (required when declining):");
    if (response === null) return;
    if (nextStatus === "declined" && !response.trim()) {
      setError("Enter a reason before declining the request.");
      return;
    }
    setError("");
    try {
      await api(`/tenant-requests/${row.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: nextStatus, response: response.trim() || null }),
      });
      setNotice("Tenant request updated.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update the tenant request.");
    }
  };

  const submitMaintenanceTriage = async (data: {
    responsibility: string;
    estimated_cost: number | null;
    response: string | null;
  }) => {
    if (!triageRequest) return;
    await api(`/tenant-requests/${triageRequest.id}/maintenance-triage`, {
      method: "PATCH",
      body: JSON.stringify(data),
    });
    setTriageRequest(null);
    setNotice(user.role === "agency" && (data.responsibility === "landlord" || data.responsibility === "shared")
      ? "Estimate sent to the landlord for approval."
      : "Responsibility recorded. The manager can now coordinate the work.");
    await load();
  };

  const submitWorkOrder = async (data: {
    stage: "schedule" | "complete";
    contractor_name: string | null;
    contractor_phone: string | null;
    scheduled_at: string | null;
    actual_cost?: number;
    completion_notes?: string;
  }) => {
    if (!workOrderRequest) return;
    const request = workOrderRequest.request;
    const response = data.stage === "complete" ? data.completion_notes : "Work order scheduled.";
    await api(`/tenant-requests/${request.id}`, {
      method: "PATCH",
      body: JSON.stringify({
        status: data.stage === "schedule" ? "in_progress" : "resolved",
        contractor_name: data.contractor_name,
        contractor_phone: data.contractor_phone,
        scheduled_at: data.scheduled_at,
        actual_cost: data.actual_cost,
        completion_notes: data.completion_notes,
        response,
      }),
    });
    setWorkOrderRequest(null);
    setNotice(data.stage === "schedule" ? "Work order scheduled." : "Maintenance issue marked resolved.");
    await load();
  };

  const decideMaintenanceEstimate = async (row: Row, decision: "approve" | "decline") => {
    let response: string | null = null;
    if (decision === "decline") {
      response = window.prompt("Why are you declining this estimate? A reason is required.");
      if (response === null) return;
      if (!response.trim()) {
        setError("Enter a reason before declining the estimate.");
        return;
      }
    }
    if (decision === "approve" && !window.confirm(`Approve the KES ${money(row.estimated_cost)} estimate?`)) return;
    setError("");
    try {
      await api(`/tenant-requests/${row.id}/owner-approval`, {
        method: "PATCH",
        body: JSON.stringify({ decision, response: response?.trim() || null }),
      });
      setNotice(decision === "approve"
        ? "Estimate approved. The agency can proceed."
        : "Estimate declined. The agency has been notified.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update the maintenance approval.");
    }
  };

  const printReceipt = (row: Row) => {
    printDocument("Rent payment receipt", [
      { label: "Tenant", value: row.tenant_name },
      { label: "Property", value: `${String(row.property_name)} · ${String(row.unit_number)}` },
      { label: "Amount", value: `KES ${money(row.amount)}` },
      { label: "Payment method", value: row.method },
      { label: "Reference", value: row.reference },
      { label: "Date", value: displayDate(row.paid_at) },
      { label: "Status", value: row.status },
    ]);
  };

  const printLeaseSummary = (row: Row) => {
    printDocument("Lease summary", [
      { label: "Tenant", value: row.tenant_name },
      { label: "Property", value: row.property_name },
      { label: "Unit", value: row.unit_number },
      { label: "Landlord", value: row.landlord_name },
      { label: "Monthly rent", value: `KES ${money(row.monthly_rent)}` },
      { label: "Rent due day", value: `Day ${row.rent_due_day} of each month` },
      { label: "Lease start", value: displayDate(row.start_date) },
      { label: "Lease end", value: displayDate(row.end_date) },
      { label: "Status", value: row.status },
    ]);
  };

  const submitCommissionProposal = async (commissionRate: number) => {
    if (!agreementProposal) return;
    await api(`/directory/agreements/${agreementProposal.id}/agency-response`, {
      method: "POST",
      body: JSON.stringify({ decision: "accept", commission_rate: commissionRate }),
    });
    setAgreementProposal(null);
    setNotice("Commission proposed. The landlord must approve it before the agreement starts.");
    await load();
  };

  const declineAgreement = async (row: Row) => {
    if (!window.confirm("Decline this management request?")) return;
    setError("");
    try {
      await api(`/directory/agreements/${row.id}/agency-response`, {
        method: "POST",
        body: JSON.stringify({ decision: "decline" }),
      });
      setNotice("Management request declined.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not decline the request.");
    }
  };

  const approveAgreement = async (row: Row) => {
    setError("");
    try {
      await api(`/directory/agreements/${row.id}/landlord-approval`, {
        method: "POST",
        body: JSON.stringify({ decision: "approve" }),
      });
      setNotice("Agency agreement approved and activated.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not approve the agreement.");
    }
  };

  const declineProposal = async (row: Row) => {
    if (!window.confirm("Decline this commission proposal? The agency will not manage this unit.")) return;
    setError("");
    try {
      await api(`/directory/agreements/${row.id}/landlord-approval`, {
        method: "POST",
        body: JSON.stringify({ decision: "decline" }),
      });
      setNotice("Commission proposal declined.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not decline the proposal.");
    }
  };

  const beginEdit = (row: Row) => {
    setEditing(row);
    setShowForm(true);
  };

  return (
    <>
      <div className="page-heading">
        <div><div className="eyebrow">{user.role === "tenant" && ["payments", "tenant-requests", "tenant-notices"].includes(name) ? "YOUR RENTAL" : "PORTFOLIO MANAGEMENT"}</div><h1>{resource.title}</h1><p className="muted">{resource.description}</p></div>
        {canCreate && <button className="button button-primary" onClick={() => { setEditing(null); setShowForm(true); }}><Plus size={15} /> {user.role === "tenant" && name === "payments" ? "Pay rent" : user.role === "tenant" && name === "tenant-requests" ? "Report an issue" : name === "tenant-notices" ? "Post notice" : `Add ${resource.singular}`}</button>}
      </div>
      {error && <div className="error-banner"><span>{error}</span><button onClick={() => setError("")} aria-label="Dismiss error"><X size={15} /></button></div>}
      {notice && <div className="success-banner"><Check size={15} />{notice}<button onClick={() => setNotice("")} aria-label="Dismiss message"><X size={15} /></button></div>}
      <div className="section-heading compact"><div><h2>{resource.title} list</h2><p className="muted">{loading ? "Loading…" : `${rows.length} record${rows.length === 1 ? "" : "s"}`}</p></div></div>
      <div className="table-card">
        {loading ? <div className="table-loading">Loading your records…</div> : rows.length ? (
          <div className="table-scroll"><table><thead><tr>{visibleColumns.map((column) => <th key={column.key} className={column.money ? "align-right" : ""}>{column.label}</th>)}{showActions && <th>ACTIONS</th>}</tr></thead>
            <tbody>{rows.map((row) => {
              const awaitingAgency = name === "agreements" && user.role === "agency" && row.status === "pending_agency";
              const awaitingLandlord = name === "agreements" && user.role === "landlord" && row.status === "pending_landlord";
              const canAssessMaintenance = name === "tenant-requests"
                && row.can_triage === true
                && row.request_type === "maintenance"
                && (
                  row.status === "submitted" && (
                    row.owner_approval_status === "declined"
                    || !row.maintenance_responsibility
                    || row.maintenance_responsibility === "undetermined"
                  )
                  || row.status === "in_progress"
                    && ["landlord", "shared"].includes(String(row.maintenance_responsibility))
                    && ["approved", "declined"].includes(String(row.owner_approval_status))
                );
              return <tr key={row.id}>
                {visibleColumns.map((column) => <td key={column.key} className={column.money ? "align-right" : ""}>
                  {column.money ? row[column.key] == null ? "—" : `KES ${money(row[column.key])}`
                    : column.dateTime ? displayDateTime(row[column.key])
                      : column.date ? displayDate(row[column.key])
                      : column.status ? <Status value={row[column.key]} />
                        : column.key === "commission_rate" ? row[column.key] == null ? "—" : `${money(row[column.key])}%`
                          : column.key === "method" ? ({ mpesa: "M-Pesa", bank_transfer: "Bank transfer", cash: "Cash", other: "Other" } as Record<string, string>)[String(row[column.key])] ?? String(row[column.key])
                          : column.key === "request_type" ? ({ maintenance: "Maintenance issue", renewal: "Lease renewal", move_out: "Move-out notice" } as Record<string, string>)[String(row[column.key])] ?? String(row[column.key])
                            : column.key === "maintenance_responsibility" ? ({ landlord: "Landlord", tenant: "Tenant", shared: "Shared", service_provider: "Service provider", undetermined: "Undetermined" } as Record<string, string>)[String(row[column.key])] ?? (row[column.key] == null ? "—" : String(row[column.key]))
                            : ["description", "response", "body"].includes(column.key) && row[column.key] != null
                              ? <span className="table-long-text" title={String(row[column.key])}>{String(row[column.key])}</span>
                              : row[column.key] == null || row[column.key] === "" ? "—" : String(row[column.key])}
                </td>)}
                {showActions && <td className="row-actions">
                  {canEdit && <><button className="table-action" onClick={() => beginEdit(row)}>Edit</button><button className="table-action danger" onClick={() => void remove(row)}>Delete</button></>}
                  {name === "payments" && user.role === "agency" && row.status === "pending" && row.provider === "manual" && <button className="table-action" onClick={() => void confirmPayment(row)}>Confirm received</button>}
                  {name === "payments" && !row.remitted_at && row.status === "completed" && <button className="table-action" onClick={() => void remit(row)}>Mark remitted</button>}
                  {name === "payments" && Boolean(row.remitted_at) && <Status value="remitted" />}
                  {name === "payments" && user.role === "tenant" && row.status === "completed" && <button className="table-action" onClick={() => printReceipt(row)}>Print receipt</button>}
                  {name === "leases" && user.role === "tenant" && <button className="table-action" onClick={() => printLeaseSummary(row)}>Print summary</button>}
                  {canAssessMaintenance && <button className="table-action" onClick={() => setTriageRequest(row)}>{row.status === "in_progress" || row.owner_approval_status === "declined" ? "Revise estimate" : "Assess issue"}</button>}
                  {name === "tenant-requests" && row.can_triage === true && row.request_type === "maintenance" && row.status === "submitted" && Boolean(row.maintenance_responsibility) && row.maintenance_responsibility !== "undetermined" && ["not_required", "approved"].includes(String(row.owner_approval_status)) && <button className="table-action" onClick={() => setWorkOrderRequest({ request: row, stage: "schedule" })}>Start work</button>}
                  {name === "tenant-requests" && row.can_triage === true && row.request_type === "maintenance" && row.status === "in_progress" && <button className="table-action" onClick={() => setWorkOrderRequest({ request: row, stage: "complete" })}>Resolve issue</button>}
                  {name === "tenant-requests" && user.role === "landlord" && row.owner_approval_status === "pending" && <>
                    <button className="table-action" onClick={() => void decideMaintenanceEstimate(row, "approve")}>Approve estimate</button>
                    <button className="table-action danger" onClick={() => void decideMaintenanceEstimate(row, "decline")}>Decline</button>
                  </>}
                  {name === "tenant-requests" && ["agency", "landlord"].includes(user.role) && ["renewal", "move_out"].includes(String(row.request_type)) && ["submitted", "in_progress"].includes(String(row.status)) && <>
                    <button className="table-action" onClick={() => void respondToTenantRequest(row, "accepted")}>Accept</button>
                    <button className="table-action danger" onClick={() => void respondToTenantRequest(row, "declined")}>Decline</button>
                  </>}
                  {awaitingAgency && <>
                    <button className="table-action" onClick={() => setAgreementProposal(row)}>Propose commission</button>
                    <button className="table-action danger" onClick={() => void declineAgreement(row)}>Decline</button>
                  </>}
                  {awaitingLandlord && <>
                    <button className="table-action" onClick={() => void approveAgreement(row)}>Approve rate</button>
                    <button className="table-action danger" onClick={() => void declineProposal(row)}>Decline</button>
                  </>}
                </td>}
              </tr>;
            })}</tbody>
          </table></div>
        ) : <Empty icon={<Receipt size={18} />} title={`No ${resource.title.toLowerCase()} yet`} description={canCreate ? `Use the button above to add your first ${resource.singular}.` : "Records connected to your account will appear here."} />}
      </div>
      {showForm && <RecordForm resource={resource} role={user.role} rows={options} initial={editing} onClose={() => { setShowForm(false); setEditing(null); }} onSave={save} />}
      {agreementProposal && <CommissionProposalModal agreement={agreementProposal} onClose={() => setAgreementProposal(null)} onSubmit={submitCommissionProposal} />}
      {triageRequest && <MaintenanceTriageModal
        request={triageRequest}
        onClose={() => setTriageRequest(null)}
        onSubmit={submitMaintenanceTriage}
      />}
      {workOrderRequest && <WorkOrderModal
        request={workOrderRequest.request}
        stage={workOrderRequest.stage}
        onClose={() => setWorkOrderRequest(null)}
        onSubmit={submitWorkOrder}
      />}
    </>
  );
}

function MaintenanceTriageModal({ request, onClose, onSubmit }: {
  request: Row;
  onClose: () => void;
  onSubmit: (data: {
    responsibility: string;
    estimated_cost: number | null;
    response: string | null;
  }) => Promise<void>;
}) {
  const [responsibility, setResponsibility] = useState(String(request.maintenance_responsibility ?? "undetermined"));
  const [estimatedCost, setEstimatedCost] = useState(
    request.estimated_cost == null ? "" : String(request.estimated_cost),
  );
  const [response, setResponse] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const needsApproval = ["landlord", "shared"].includes(responsibility);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (needsApproval && !estimatedCost) {
      setError("Enter the estimated cost before requesting landlord approval.");
      return;
    }
    if (estimatedCost && (!Number.isFinite(Number(estimatedCost)) || Number(estimatedCost) < 0)) {
      setError("Enter a valid non-negative estimated cost.");
      return;
    }
    setSaving(true);
    try {
      await onSubmit({
        responsibility,
        estimated_cost: estimatedCost ? Number(estimatedCost) : null,
        response: response.trim() || null,
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not assess this maintenance issue.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="record-modal" role="dialog" aria-modal="true" aria-labelledby="maintenance-title">
        <div className="modal-heading">
          <div><div className="eyebrow">MAINTENANCE TRIAGE</div><h2 id="maintenance-title">{request.status === "in_progress" ? "Revise estimate" : "Assess issue"}</h2></div>
          <button className="icon-button" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <p className="muted">{String(request.subject)} · {String(request.property_name)} / Unit {String(request.unit_number)}</p>
        <form className="record-form" onSubmit={submit}>
          {error && <div className="error-banner">{error}</div>}
          <label>Who is responsible?
            <select value={responsibility} onChange={(event) => setResponsibility(event.target.value)} required>
              <option value="landlord">Landlord / property owner</option>
              <option value="tenant">Tenant</option>
              <option value="shared">Shared between landlord and tenant</option>
              <option value="service_provider">Internet or service provider</option>
              <option value="undetermined">Not determined yet</option>
            </select>
          </label>
          <label>{responsibility === "shared" ? "Estimated landlord share (KES)" : "Estimated cost (KES)"}{needsApproval && <span className="required"> *</span>}
            <input
              type="number" min="0" step="0.01" value={estimatedCost}
              onChange={(event) => setEstimatedCost(event.target.value)}
              required={needsApproval}
            />
          </label>
          <label>Update for tenant / approval note
            <textarea rows={4} maxLength={4000} value={response} onChange={(event) => setResponse(event.target.value)} />
          </label>
          {needsApproval && <div className="form-note">The landlord must approve this {responsibility === "shared" ? "share of the estimate" : "estimate"} before the agency can start the work.</div>}
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={onClose}>Cancel</button>
            <button className="button button-primary" disabled={saving}>{saving ? "Submitting…" : needsApproval ? request.status === "in_progress" ? "Request revised approval" : "Send for approval" : "Save assessment"} <ArrowRight size={15} /></button>
          </div>
        </form>
      </section>
    </div>
  );
}

function WorkOrderModal({ request, stage, onClose, onSubmit }: {
  request: Row;
  stage: "schedule" | "complete";
  onClose: () => void;
  onSubmit: (data: {
    stage: "schedule" | "complete";
    contractor_name: string | null;
    contractor_phone: string | null;
    scheduled_at: string | null;
    actual_cost?: number;
    completion_notes?: string;
  }) => Promise<void>;
}) {
  const [contractorName, setContractorName] = useState(String(request.contractor_name ?? ""));
  const [contractorPhone, setContractorPhone] = useState(String(request.contractor_phone ?? ""));
  const [scheduledAt, setScheduledAt] = useState(request.scheduled_at
    ? new Date(String(request.scheduled_at)).toISOString().slice(0, 16)
    : "");
  const [actualCost, setActualCost] = useState(request.actual_cost == null ? "" : String(request.actual_cost));
  const [completionNotes, setCompletionNotes] = useState(String(request.completion_notes ?? ""));
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (stage === "complete" && (!actualCost || !completionNotes.trim())) {
      setError("Enter the final cost and completion notes before resolving the issue.");
      return;
    }
    if (actualCost && (!Number.isFinite(Number(actualCost)) || Number(actualCost) < 0)) {
      setError("Enter a valid non-negative final cost.");
      return;
    }
    setSaving(true);
    try {
      await onSubmit({
        stage,
        contractor_name: contractorName.trim() || null,
        contractor_phone: contractorPhone.trim() || null,
        scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : null,
        ...(stage === "complete" ? {
          actual_cost: Number(actualCost),
          completion_notes: completionNotes.trim(),
        } : {}),
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update this work order.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="record-modal" role="dialog" aria-modal="true" aria-labelledby="work-order-title">
        <div className="modal-heading">
          <div><div className="eyebrow">MAINTENANCE WORK ORDER</div><h2 id="work-order-title">{stage === "schedule" ? "Schedule repair" : "Complete repair"}</h2></div>
          <button className="icon-button" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <p className="muted">{String(request.subject)} · {String(request.property_name)} / Unit {String(request.unit_number)}</p>
        {error && <div className="error-banner">{error}</div>}
        <form className="record-form" onSubmit={submit}>
          <label>Contractor name
            <input value={contractorName} onChange={(event) => setContractorName(event.target.value)} maxLength={160} />
          </label>
          <label>Contractor phone
            <input type="tel" value={contractorPhone} onChange={(event) => setContractorPhone(event.target.value)} maxLength={32} />
          </label>
          <label>Scheduled visit
            <input type="datetime-local" value={scheduledAt} onChange={(event) => setScheduledAt(event.target.value)} />
          </label>
          {stage === "complete" && <>
            <label>{request.maintenance_responsibility === "shared" ? "Final landlord share (KES)" : "Final cost (KES)"}<span className="required"> *</span>
              <input type="number" min="0" step="0.01" value={actualCost} onChange={(event) => setActualCost(event.target.value)} required />
            </label>
            <label>Completion notes<span className="required"> *</span>
              <textarea rows={4} maxLength={4000} value={completionNotes} onChange={(event) => setCompletionNotes(event.target.value)} required />
            </label>
            <div className="form-note">The final landlord cost cannot exceed the approved estimate. If the estimate has changed, obtain approval for the revised amount before resolving.</div>
          </>}
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={onClose}>Cancel</button>
            <button className="button button-primary" disabled={saving}>{saving ? "Saving…" : stage === "schedule" ? "Start work" : "Mark resolved"} <ArrowRight size={15} /></button>
          </div>
        </form>
      </section>
    </div>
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
    if (!initial) {
      return Object.fromEntries(resource.fields
        .filter((field) => field.defaultValue !== undefined)
        .map((field) => [field.name, field.defaultValue ?? ""]));
    }
    return Object.fromEntries(resource.fields.map((field) => {
      const raw = initial[field.name];
      return [field.name, raw == null ? "" : field.type === "datetime-local" ? new Date(String(raw)).toISOString().slice(0, 16) : String(raw)];
    }));
  });
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const fields = resource.fields.filter((field) =>
    (!initial || field.editable)
    && !(role === "landlord" && resource === resources.properties && field.name === "landlord_id")
    && !(role === "landlord" && resource === resources.agreements && field.name === "commission_rate")
    && !(role === "agency" && resource === resources.leases && !initial && field.name === "status")
    && !(role === "tenant" && resource === resources.payments && field.name === "paid_at")
    && !(role !== "tenant" && resource === resources.payments && field.name === "payer_phone"),
  );

  const update = (key: string, value: string) => setValues((current) => ({ ...current, [key]: value }));
  const isTenantPayment = role === "tenant" && resource === resources.payments;

  function isRequired(field: Field) {
    return field.required
      || (isTenantPayment && field.name === "payer_phone" && values.method === "mpesa")
      || (isTenantPayment && field.name === "reference" && values.method === "bank_transfer");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    const data: Record<string, unknown> = {};
    for (const field of fields) {
      const raw = values[field.name] ?? "";
      if (isRequired(field) && !raw) {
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
        <div className="modal-heading"><div><div className="eyebrow">{initial ? "UPDATE RECORD" : isTenantPayment ? "RENT PAYMENT" : "NEW RECORD"}</div><h2 id="record-title">{initial ? `Edit ${resource.singular}` : isTenantPayment ? "Pay rent" : `Add ${resource.singular}`}</h2></div><button className="icon-button" onClick={onClose} aria-label="Close"><X size={18} /></button></div>
        {error && <div className="error-banner">{error}</div>}
        <form className="record-form" onSubmit={submit}>
          {fields.map((field) => (
            <label key={field.name}>{field.label}{isRequired(field) && <span className="required"> *</span>}
              {field.type === "select" ? <select required={isRequired(field)} value={values[field.name] ?? ""} onChange={(event) => {
                const value = event.target.value;
                if (isTenantPayment && field.name === "lease_id") {
                  const lease = (rows.leases ?? []).find((row) => row.id === value);
                  setValues((current) => ({ ...current, lease_id: value, amount: lease?.monthly_rent == null ? current.amount ?? "" : String(lease.monthly_rent) }));
                } else update(field.name, value);
              }}>
                <option value="">Select {field.label.toLowerCase()}</option>
                {field.options?.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
                {field.resource && (rows[field.resource] ?? []).map((option) => <option key={option.id} value={option.id}>{option.name ? `${option.name}${option.unit_number ? ` · ${option.unit_number}` : ""}` : `${option.property_name ?? ""} · ${option.unit_number ?? option.id}`}</option>)}
              </select> : field.type === "textarea" ? <textarea
                rows={4} value={values[field.name] ?? ""}
                onChange={(event) => update(field.name, event.target.value)}
                required={isRequired(field)} maxLength={4000}
              /> : <input
                type={field.type ?? "text"} value={values[field.name] ?? ""}
                onChange={(event) => update(field.name, event.target.value)}
                required={isRequired(field)} min={field.min} max={field.max} step={field.step}
                minLength={field.type === "password" ? 8 : undefined}
                autoComplete={field.type === "password" ? "new-password" : undefined}
              />}
            </label>
          ))}
          {resource === resources.agreements && role === "landlord" && !initial && <div className="form-note">Choose one of your units and an agency. The agency will propose a commission rate; the agreement starts only after you approve that rate.</div>}
          {resource === resources.leases && role === "agency" && !initial && <div className="form-note">Confirm a tenant who already has a RentSoko account for a unit under your active management. The tenant will see the unit and assigned agency in their portal.</div>}
          {resource === resources.payments && !initial && role === "agency" && <div className="form-note">Record rent that has already been received. Payments submitted by tenants remain pending until you confirm them.</div>}
          {resource === resources.payments && !initial && role === "tenant" && <div className="form-note">M-Pesa sends a checkout prompt to your phone and accepts whole-KES amounts. Bank transfers, cash and other payments stay pending until your agency confirms receipt.</div>}
          {resource === resources["tenant-requests"] && !initial && role === "tenant" && <div className="form-note">Your report goes to the assigned property manager. The agency or landlord will assess responsibility against the lease. Landlord-funded estimates must be approved by the owner before agency work proceeds.</div>}
          {resource === resources["tenant-notices"] && !initial && <div className="form-note">This notice will be shared with the tenant on the selected active lease.</div>}
          <div className="modal-actions"><button type="button" className="button button-quiet" onClick={onClose}>Cancel</button><button className="button button-primary" disabled={saving}>{saving ? "Submitting…" : initial ? "Save changes" : isTenantPayment ? "Initiate payment" : role === "tenant" && resource === resources["tenant-requests"] ? "Send request" : resource === resources["tenant-notices"] ? "Post notice" : `Save ${resource.singular}`} <ArrowRight size={15} /></button></div>
        </form>
      </section>
    </div>
  );
}

function CommissionProposalModal({ agreement, onClose, onSubmit }: {
  agreement: Row;
  onClose: () => void;
  onSubmit: (commissionRate: number) => Promise<void>;
}) {
  const [commissionRate, setCommissionRate] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setSaving(true);
    try {
      await onSubmit(Number(commissionRate));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not propose the commission.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="record-modal" role="dialog" aria-modal="true" aria-labelledby="commission-title">
        <div className="modal-heading">
          <div><div className="eyebrow">AGENCY RESPONSE</div><h2 id="commission-title">Propose commission</h2></div>
          <button className="icon-button" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <p className="muted">{String(agreement.property_name)} · Unit {String(agreement.unit_number)}. The landlord must approve your proposed rate before management starts.</p>
        {error && <div className="error-banner">{error}</div>}
        <form className="record-form" onSubmit={submit}>
          <label>Commission rate (%)<input type="number" min="0" max="100" step="0.01" value={commissionRate} onChange={(event) => setCommissionRate(event.target.value)} required autoFocus /></label>
          <div className="modal-actions">
            <button type="button" className="button button-quiet" onClick={onClose}>Cancel</button>
            <button className="button button-primary" disabled={saving}>{saving ? "Submitting…" : "Send proposal"} <ArrowRight size={15} /></button>
          </div>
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
          <label>New password<input type="password" required minLength={8} autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /></label>
          <button className="button button-primary" disabled={saving}>{saving ? "Updating…" : "Update password"} <ArrowRight size={15} /></button>
        </form>
      </section>
    </>
  );
}

export default App;
