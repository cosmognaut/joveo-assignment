import { useEffect, useState } from "react";
import { Wordmark } from "./Brand";

export interface NavbarProps {
  page: "landing" | "workbench";
  onGoHome: () => void;
  onOpenWorkbench: () => void;
  onNewRun?: () => void;
}

function scrollToHowItWorks(attempt = 0) {
  const target = document.getElementById("how-it-works");
  if (target) {
    target.scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  if (attempt < 40) {
    window.requestAnimationFrame(() => scrollToHowItWorks(attempt + 1));
  }
}

export function Navbar({
  page,
  onGoHome,
  onOpenWorkbench,
  onNewRun,
}: NavbarProps) {
  const [scrolled, setScrolled] = useState(() =>
    typeof window !== "undefined" ? window.scrollY > 40 : false,
  );

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 40);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const handleHowItWorks = () => {
    if (page === "workbench") {
      onGoHome();
    }
    scrollToHowItWorks();
  };

  const linkClass = scrolled
    ? "cursor-pointer text-[15px] font-medium text-white/85 transition-colors duration-300 hover:text-white"
    : "cursor-pointer text-[15px] font-medium text-[#0A0E1F]/85 transition-colors duration-300 hover:text-[#0A0E1F]";

  return (
    <header
      className={`fixed top-0 left-0 right-0 z-50 h-[72px] w-full px-6 transition-colors duration-300 md:px-10 ${
        scrolled ? "bg-[#080C1F]/80 backdrop-blur-md" : "bg-transparent"
      }`}
    >
      <div className="flex h-full w-full items-center justify-between">
        <Wordmark onClick={onGoHome} inverted={scrolled} />

        <nav className="hidden items-center gap-8 md:flex">
          <button type="button" onClick={handleHowItWorks} className={linkClass}>
            How it works
          </button>
          <a
            href="https://github.com/cosmognaut/joveo-assignment"
            target="_blank"
            rel="noreferrer"
            className={linkClass}
          >
            View repository
          </a>
        </nav>

        <div className="flex items-center">
          <button
            type="button"
            onClick={
              page === "workbench"
                ? (onNewRun ?? onOpenWorkbench)
                : onOpenWorkbench
            }
            className="btn-pave btn-pave-primary h-11 cursor-pointer whitespace-nowrap px-5 text-sm"
          >
            {page === "workbench" ? "New Run" : "Launch Vedette"}
          </button>
        </div>
      </div>
    </header>
  );
}
