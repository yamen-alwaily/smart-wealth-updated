/**
 * Smart Wealth — Promo 4 Client Controller
 * - Color-scheme toggle synced with <meta name="color-scheme">, localStorage & storage events
 * - Native <dialog closedby="any"> + commandfor/command progressive fallbacks
 * - Accessible Shariah point score hover/focus tooltips (popover="hint" + interestfor fallback)
 */
(function () {
  'use strict';

  function getStoredTheme() {
    try {
      return localStorage.getItem('color-scheme');
    } catch (_) {
      return null;
    }
  }

  function applyTheme(scheme) {
    const resolved = scheme === 'light' ? 'light' : 'dark';
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (meta) {
      meta.content = resolved;
    }
    document.documentElement.dataset.theme = resolved;
    document.dispatchEvent(new CustomEvent('sw:themechange', { detail: { theme: resolved } }));
  }

  window.swToggleTheme = function () {
    const current = document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
    const next = current === 'dark' ? 'light' : 'dark';
    try {
      localStorage.setItem('color-scheme', next);
    } catch (_) {
      /* Storage blocked: still apply theme in memory */
    }
    applyTheme(next);
  };

  window.addEventListener('storage', function (event) {
    if (event.key === 'color-scheme') {
      applyTheme(event.newValue || 'dark');
    }
  });

  function initDialogs() {
    // Fallback for declarative command="show-modal" / command="close" where unsupported
    if (!('commandForElement' in HTMLButtonElement.prototype)) {
      document.addEventListener('click', function (event) {
        const trigger = event.target.closest('button[command][commandfor]');
        if (!trigger) return;
        const target = document.getElementById(trigger.getAttribute('commandfor'));
        if (!target || target.tagName !== 'DIALOG') return;
        const cmd = trigger.getAttribute('command');
        if (cmd === 'show-modal' && !target.open) {
          target.showModal();
        } else if (cmd === 'close' && target.open) {
          target.close();
        }
      });
    }

    // Fallback for closedby="any" light-dismiss (pointerdown + pointerup outside content rect)
    if (!('closedBy' in HTMLDialogElement.prototype)) {
      const outside = function (e, dialog) {
        const r = dialog.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      document.querySelectorAll('dialog[closedby="any"]').forEach(function (dialog) {
        let pressedOutside = false;
        dialog.addEventListener('pointerdown', function (e) {
          pressedOutside = outside(e, dialog);
        });
        dialog.addEventListener('pointerup', function (e) {
          if (pressedOutside && outside(e, dialog) && dialog.open) {
            dialog.close();
          }
        });
      });
    }
  }

  function initScoreTooltips() {
    const ownedTriggers = new WeakSet();
    const triggers = Array.from(document.querySelectorAll('[interestfor]'));
    if (!triggers.length) return;

    // 1. Wire explicit ARIA upfront before any interaction
    triggers.forEach(function (trigger) {
      const tipId = trigger.getAttribute('interestfor');
      const tip = tipId ? document.getElementById(tipId) : null;
      if (!tip || tip.getAttribute('popover') !== 'hint') return;

      if (!tip.hasAttribute('role')) {
        tip.setAttribute('role', 'tooltip');
      }
      if (trigger.getAttribute('popovertarget') === tipId) {
        if (!trigger.hasAttribute('aria-expanded')) {
          trigger.setAttribute('aria-expanded', 'false');
          ownedTriggers.add(trigger);
        }
      } else if (!trigger.hasAttribute('aria-describedby')) {
        trigger.setAttribute('aria-describedby', tipId);
      }
    });

    // 2. Sync aria-expanded from popover toggle event (capturing phase, as toggle does not bubble)
    document.addEventListener('toggle', function (event) {
      const tip = event.target;
      if (!tip || !tip.id) return;
      const isOpen = event.newState === 'open';
      document.querySelectorAll('[interestfor="' + CSS.escape(tip.id) + '"]').forEach(function (tr) {
        if (ownedTriggers.has(tr)) {
          tr.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
        }
      });
    }, true);

    // 3. Where popover="hint" is unsupported, promote toggletips to "auto" on beforetoggle
    const supportsPopover = Object.hasOwn(HTMLElement.prototype, 'popover');
    if (supportsPopover) {
      const probe = document.createElement('div');
      probe.popover = 'hint';
      if (probe.popover !== 'hint') {
        document.addEventListener('beforetoggle', function (event) {
          const target = event.target;
          if (!target || !target.id) return;
          const isToggletip = target.getAttribute('popover') === 'hint'
            && document.querySelector('[popovertarget="' + CSS.escape(target.id) + '"]');
          if (event.newState === 'open' && isToggletip) {
            target.popover = 'auto';
          }
        }, true);
      }
    }

    // 4. Feature-detected hover/focus fallback when native interestfor is unavailable
    const supportsInterest = 'interestForElement' in HTMLButtonElement.prototype;
    const supportsAnchorArea = window.CSS && CSS.supports && CSS.supports('position-area: block-start');

    function positionTooltip(trigger, tip) {
      if (supportsAnchorArea) return;
      tip.classList.add('js-anchored');
      const rect = trigger.getBoundingClientRect();
      const tipRect = tip.getBoundingClientRect();
      const gap = 8;
      let top = rect.top - tipRect.height - gap;
      if (top < 8) {
        top = rect.bottom + gap;
      }
      let left = rect.left + (rect.width / 2) - (tipRect.width / 2);
      left = Math.max(10, Math.min(window.innerWidth - tipRect.width - 10, left));
      tip.style.top = top + 'px';
      tip.style.left = left + 'px';
    }

    if (!supportsInterest) {
      let activeTip = null;
      let activeTrigger = null;

      function hideTip(tip) {
        if (!tip) return;
        if (supportsPopover) {
          try {
            if (tip.matches(':popover-open')) tip.hidePopover();
          } catch (_) { /* ignore */ }
        } else {
          tip.classList.remove(':popover-open');
          tip.style.display = 'none';
        }
        if (activeTip === tip) {
          activeTip = null;
          activeTrigger = null;
        }
      }

      function showTip(trigger, tip) {
        if (activeTip && activeTip !== tip) {
          hideTip(activeTip);
        }
        activeTip = tip;
        activeTrigger = trigger;
        if (supportsPopover) {
          try {
            if (!tip.matches(':popover-open')) tip.showPopover();
          } catch (_) { /* ignore */ }
        } else {
          tip.classList.add(':popover-open');
          tip.style.display = 'block';
        }
        requestAnimationFrame(function () {
          positionTooltip(trigger, tip);
        });
      }

      triggers.forEach(function (trigger) {
        const tipId = trigger.getAttribute('interestfor');
        const tip = tipId ? document.getElementById(tipId) : null;
        if (!tip) return;
        let closeTimer = null;

        function cancelClose() {
          if (closeTimer) {
            clearTimeout(closeTimer);
            closeTimer = null;
          }
        }

        function scheduleClose() {
          cancelClose();
          closeTimer = setTimeout(function () {
            hideTip(tip);
          }, 120);
        }

        trigger.addEventListener('pointerenter', function () {
          cancelClose();
          showTip(trigger, tip);
        });
        trigger.addEventListener('pointerleave', scheduleClose);
        trigger.addEventListener('focus', function () {
          cancelClose();
          showTip(trigger, tip);
        });
        trigger.addEventListener('blur', scheduleClose);

        // Keep tooltip hoverable per WCAG 1.4.13
        tip.addEventListener('pointerenter', cancelClose);
        tip.addEventListener('pointerleave', scheduleClose);

        // Ensure click/tap also positions it cleanly
        trigger.addEventListener('click', function () {
          requestAnimationFrame(function () {
            positionTooltip(trigger, tip);
          });
        });
      });

      document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && activeTip) {
          hideTip(activeTip);
        }
      });

      window.addEventListener('scroll', function () {
        if (activeTip && activeTrigger) {
          positionTooltip(activeTrigger, activeTip);
        }
      }, true);
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    applyTheme(getStoredTheme() || 'dark');
    initDialogs();
    initScoreTooltips();
  });
})();
