"""Optional integration test with Playwright and Chromium."""

import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

from collector import Monitor


def _require(condition, message):
    if not condition:
        raise AssertionError(message)


def smoke():
    """Run headless Chromium verification of the PulseNado dashboard UI."""
    executable = shutil.which('chromium')
    if not executable:
        raise RuntimeError('chromium binary not found in PATH')

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=executable)
        page = browser.new_page(viewport={'width': 1070, 'height': 755})
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.on('console', lambda msg: errors.append(msg.text) if msg.type == 'error' else None)
        page.add_init_script(
            'window.calls=[];'
            'window.webkit={messageHandlers:{pulse:{postMessage:x=>calls.push(JSON.parse(x))}}}'
        )
        page.goto(Path('index.html').resolve().as_uri())

        csp = page.locator('meta[http-equiv="Content-Security-Policy"]').get_attribute('content') or ''
        _require('unsafe-inline' not in csp, f'CSP must not allow unsafe-inline: {csp}')
        _require(page.locator('a.skip-link[href="#main"]').count() == 1, 'Missing skip link')

        sample = Monitor().sample()
        page.evaluate('d => update(d)', sample)
        _require(page.inner_text('#host') == sample['host'], 'Host title mismatch')
        _require(page.locator('#cores canvas').count() == len(sample['cores']), 'Core count mismatch')

        page.click('#pause')
        page.evaluate('d => update(d)', {**sample, 'host': 'test'})
        _require(page.inner_text('#host') == sample['host'], 'Host changed while paused')
        page.click('#pause')
        _require(page.inner_text('#host') == 'test', 'Host did not update after resume')

        xss_payload = '<img src=x onerror="window.__xss=1">'
        xss_sample = {
            **sample,
            'host': xss_payload,
            'procs': [[9999, xss_payload, 'ray', 1.5, 4096, 123.0]],
        }
        page.evaluate('d => update(d)', xss_sample)
        _require(page.inner_text('#host') == xss_payload, 'XSS host text was not rendered verbatim')
        _require(not page.evaluate('Boolean(window.__xss)'), 'XSS payload executed')

        page.click('text=Processes')
        _require(page.locator('tbody img').count() == 0, 'Unexpected HTML element injected into table')
        page.fill('#search', 'impossible-name-abcdefg')
        _require(not page.locator('tbody tr').count(), 'Search did not filter rows')
        page.fill('#search', '')
        page.locator('tbody button').first.click()
        page.click('#back')

        page.click('text=Storage')
        _require(page.locator('#drives article').count() > 0, 'No storage cards rendered')
        page.click('text=Sensors')

        page.click('#hosts')
        page.fill('#target', '-oProxyCommand=id')
        page.click('#connect')
        _require(page.locator('#target-error').is_visible(), 'Invalid SSH host did not show inline error')
        page.fill('#target', 'yeet')
        page.click('#connect')
        _require(page.evaluate('calls.at(-1).host') == 'yeet', 'Connect call missing yeet')

        page.evaluate('d => update(d)', sample)
        page.click('text=Processes')
        _require(not page.locator('tbody button').count(), 'Remote host exposed process kill buttons')

        page.click('text=Overview')
        page.click('#colors')
        _require(page.locator('html').get_attribute('data-accent') == '1', 'Accent attribute did not cycle')
        page.select_option('#period', '300')
        _require(not errors, f'Browser errors detected: {errors}')
        browser.close()


if __name__ == '__main__':
    smoke()
