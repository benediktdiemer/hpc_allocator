###################################################################################################
#
# This file is part of the HPC allocator code for the UMD astronomy department
#
# (c) Benedikt Diemer + Claude
#
###################################################################################################

# Plots of the historical usage, based on the quarter yaml files. Must be run from the exec
# directory (like run.py). Creates:
#
# - For each quarter, a two-ring pie chart of the quarterly allocation: groups on the inner ring,
#   their users on the outer ring, plus the unused (or, for the current quarter, remaining) time.
# - The same chart summed over all completed quarters.
# - A summary of the usage by allocation period, summed over all completed quarters.

import argparse
import datetime
import glob
import os
import yaml
import numpy as np

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.colors as mcolors
import matplotlib.patches

import config

###################################################################################################
# STYLE
###################################################################################################

# Categorical palette in fixed order (validated for color-vision deficiencies in this order). The
# groups with the largest all-time usage are assigned slots in this order; all others are folded
# into "Other groups", so that each group keeps the same color in all plots.
palette = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647']
color_other_grps = '#8c8c8c'
color_unused = '#e7e7e7'
color_unattributed = '#c2c2c2'
color_ink = '#191919'
color_ink_secondary = '#666666'
color_axis = '#c2c2c2'
color_grid = '#e7e7e7'

label_other_grps = 'Other groups'

# If the user's matplotlib style renders text with LaTeX, special characters must be escaped
use_tex = matplotlib.rcParams['text.usetex']
pct_sign = r'\%' if use_tex else '%'

# Users whose share of the plotted total is below this fraction are combined into one wedge per
# group. Wedges below the label fractions are not labeled.
user_min_frac = 0.01
label_min_frac_grp = 0.025
label_min_frac_usr = 0.015

# Quarters that are excluded from the plots summed over all quarters. In 2025 Q4, the system only
# started tracking on 2025/10/21, so part of the usage was not attributed to groups.
quarters_exclude_from_sum = ['2025_Q4']

###################################################################################################
# MAIN
###################################################################################################

def main():

    parser = argparse.ArgumentParser(description = 'Plots of historical HPC usage.')
    parser.add_argument('-out_dir', type = str, default = 'plots', help = 'Output directory')
    parser.add_argument('-format', type = str, default = 'pdf', help = 'File format, e.g. pdf or png')
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok = True)

    quarters = loadQuarters()
    grp_colors = getGroupColors(quarters)
    completed = [q for q in quarters if (q['complete'] and (not q['tag'] in quarters_exclude_from_sum))]

    # Plots of completed quarters do not change, so they are only created once. The plot of the
    # quarter in progress is always updated.
    for q in quarters:
        fname = '%s/usage_%s.%s' % (args.out_dir, q['tag'], args.format)
        if q['complete'] and os.path.exists(fname):
            print('Found %s, skipping.' % (fname))
            continue
        plotUsagePie(q, grp_colors, fname)

    if len(completed) > 0:
        q_sum = sumQuarters(completed)
        fname = '%s/usage_all_quarters.%s' % (args.out_dir, args.format)
        plotUsagePie(q_sum, grp_colors, fname)
        fname = '%s/usage_by_period.%s' % (args.out_dir, args.format)
        plotPeriodSummary(completed, fname)

    return

###################################################################################################
# DATA
###################################################################################################

# Read all quarter files and reduce them to the usage per group and user, the usage per period, and
# the unused time. All SU values are converted to kSU. A quarter is complete if its final period
# has ended.
#
# The unused time is the remaining allocation at the start of the last recorded period minus the
# usage in that period. Any part of the allocation that is neither unused nor attributed to a
# group is listed as unattributed (e.g., usage before the system started tracking).

def loadQuarters():

    cfg = config.getConfig()
    n_periods = cfg['n_periods']
    today = datetime.date.today()

    quarters = []
    for fn in sorted(glob.glob(os.path.join(cfg['yaml_dir'], 'quarter_*.yaml'))):

        pFile = open(fn, 'r')
        dic_q = yaml.safe_load(pFile)
        pFile.close()

        # Name is quarter_<idx>_<year>_<quarter>.yaml
        w = os.path.basename(fn).split('.')[0].split('_')
        yr = int(w[2])
        q_yr = int(w[3])

        prds = dic_q['periods']
        ps = sorted(prds.keys())
        p_last = ps[-1]

        q = {}
        q['tag'] = '%04d_Q%d' % (yr, q_yr)
        q['complete'] = ((len(ps) == n_periods) and (prds[p_last]['end_date'] < today))
        q['quota'] = dic_q['q_su_quota_astr'] / 1000.0
        q['start_date'] = prds[ps[0]]['start_date']
        q['end_date'] = prds[p_last]['end_date']
        if q['complete']:
            q['title'] = '%d Q%d (%s to %s)' % (yr, q_yr, q['start_date'].strftime('%Y/%m/%d'),
                                              q['end_date'].strftime('%Y/%m/%d'))
        else:
            q['title'] = '%d Q%d (in progress, as of %s)' % (yr, q_yr, today.strftime('%Y/%m/%d'))

        grps = {}
        q['periods'] = []
        for p in ps:
            prd = prds[p]
            used_p = 0.0
            for grp in prd['groups']:
                g = prd['groups'][grp]
                if not grp in grps:
                    grps[grp] = {'total': 0.0, 'users': {}}
                grps[grp]['total'] += g['su_usage'] / 1000.0
                used_p += g['su_usage'] / 1000.0
                for usr in g['users']:
                    usrs = grps[grp]['users']
                    usrs[usr] = usrs.get(usr, 0.0) + g['users'][usr]['su_usage'] / 1000.0
            q['periods'].append({'p': p, 'used': used_p, 'avail': prd['su_avail'] / 1000.0,
                                 'days': (prd['end_date'] - prd['start_date']).days + 1})
        q['groups'] = grps
        q['used'] = sum([grps[grp]['total'] for grp in grps])
        q['unused'] = max(q['periods'][-1]['avail'] - q['periods'][-1]['used'], 0.0)
        q['unattributed'] = max(q['quota'] - q['used'] - q['unused'], 0.0)
        q['days'] = (q['end_date'] - q['start_date']).days + 1
        quarters.append(q)

    return quarters

###################################################################################################

def sumQuarters(quarters):

    q_sum = {}
    q_sum['tag'] = 'all'
    q_sum['complete'] = True
    q_sum['title'] = 'All completed quarters (%s to %s)' % (quarters[0]['start_date'].strftime('%Y/%m/%d'),
                                                           quarters[-1]['end_date'].strftime('%Y/%m/%d'))
    grps = {}
    for k in ['quota', 'used', 'unused', 'unattributed']:
        q_sum[k] = sum([q[k] for q in quarters])
    for q in quarters:
        for grp in q['groups']:
            if not grp in grps:
                grps[grp] = {'total': 0.0, 'users': {}}
            grps[grp]['total'] += q['groups'][grp]['total']
            for usr, su in q['groups'][grp]['users'].items():
                grps[grp]['users'][usr] = grps[grp]['users'].get(usr, 0.0) + su
    q_sum['groups'] = grps

    return q_sum

###################################################################################################

# Assign palette slots to groups by all-time usage, so that colors are the same in every plot.

def getGroupColors(quarters):

    totals = {}
    for q in quarters:
        for grp in q['groups']:
            totals[grp] = totals.get(grp, 0.0) + q['groups'][grp]['total']
    grps_sorted = sorted(totals.keys(), key = lambda g: -totals[g])

    grp_colors = {}
    for i, grp in enumerate(grps_sorted):
        if i < len(palette):
            grp_colors[grp] = palette[i]
        else:
            grp_colors[grp] = None

    return grp_colors

###################################################################################################
# PLOTS
###################################################################################################

def texEscape(s):
    
    if use_tex:
        for c in ['_', '&', '#', '$']:
            s = s.replace(c, '\\' + c)
    
    return s

###################################################################################################

def lighten(color, frac):

    rgb = mcolors.to_rgb(color)

    return tuple([c + (1.0 - c) * frac for c in rgb])

###################################################################################################

def kSUString(x):

    if x >= 1000.0:
        return '%.2f MSU' % (x / 1000.0)
    else:
        return '%.0f kSU' % (x)

###################################################################################################

# Two-ring pie: groups (inner) and their users (outer), plus unused and unattributed time, all as
# fractions of the total allocation.

def plotUsagePie(q, grp_colors, fname):

    total = q['quota']

    # Collect inner wedges: named groups in order of usage, then other groups
    inner = []
    other = {'label': label_other_grps, 'value': 0.0, 'color': color_other_grps, 'users': {}}
    for grp in sorted(q['groups'].keys(), key = lambda g: -q['groups'][g]['total']):
        g = q['groups'][grp]
        if g['total'] <= 0.0:
            continue
        if grp_colors.get(grp, None) is None:
            other['value'] += g['total']
            other['users']['%s/%s' % (grp, 'all')] = g['total']
        else:
            inner.append({'label': texEscape(grp), 'value': g['total'], 'color': grp_colors[grp], 'users': g['users']})
    if other['value'] > 0.0:
        inner.append(other)
    n_grp_wedges = len(inner)
    if q['unattributed'] > 1E-3 * total:
        inner.append({'label': 'Unattributed', 'value': q['unattributed'], 'color': color_unattributed})
    if q['complete']:
        label_unused = 'Unused'
    else:
        label_unused = 'Remaining'
    inner.append({'label': label_unused, 'value': q['unused'], 'color': color_unused})

    # Collect outer wedges. Within each group, users sorted by usage get progressively lighter
    # shades of the group color; small users are combined. Non-group wedges are continued.
    outer = []
    for i, w in enumerate(inner):
        if i >= n_grp_wedges:
            outer.append({'label': None, 'value': w['value'], 'color': w['color']})
            continue
        usrs = sorted([(u, v) for u, v in w['users'].items() if v > 0.0], key = lambda t: -t[1])
        named = [(u, v) for u, v in usrs if v >= user_min_frac * total]
        if w['label'] == label_other_grps:
            named = []
        rest = w['value'] - sum([v for u, v in named])
        n_shades = len(named) + (1 if rest > 1E-6 * total else 0)
        for j, (u, v) in enumerate(named):
            frac = 0.15 + 0.55 * j / max(n_shades, 1)
            outer.append({'label': texEscape(u), 'value': v, 'color': lighten(w['color'], frac)})
        if rest > 1E-6 * total:
            outer.append({'label': None, 'value': rest, 'color': lighten(w['color'], 0.75)})

    # Draw. Wedges are separated by thin gaps in the surface color.
    fig, ax = plt.subplots(figsize = (11.0, 7.5))
    wedge_props = dict(edgecolor = 'white', linewidth = 1.2)
    r_in = 0.62
    r_out = 0.98
    w_in = 0.34
    w_out = r_out - r_in - 0.02
    kw = dict(startangle = 90, counterclock = False, wedgeprops = dict(width = w_in, **wedge_props))
    wedges_in, _ = ax.pie([w['value'] for w in inner], radius = r_in, colors = [w['color'] for w in inner], **kw)
    kw['wedgeprops'] = dict(width = w_out, **wedge_props)
    wedges_out, _ = ax.pie([w['value'] for w in outer], radius = r_out, colors = [w['color'] for w in outer], **kw)
    ax.set_aspect('equal')

    # Label large group wedges inside the inner ring with their percentage
    for wdg, w in zip(wedges_in, inner):
        frac = w['value'] / total
        if frac < label_min_frac_grp:
            continue
        x, y = wedgeCenter(wdg, r_in - w_in / 2.0)
        lum = 0.2126 * mcolors.to_rgb(w['color'])[0] + 0.7152 * mcolors.to_rgb(w['color'])[1] \
            + 0.0722 * mcolors.to_rgb(w['color'])[2]
        c = color_ink if lum > 0.55 else 'white'
        ax.text(x, y, '%.0f%s' % (100.0 * frac, pct_sign), ha = 'center', va = 'center', fontsize = 9, color = c)

    # Label large user wedges outside the outer ring
    for wdg, w in zip(wedges_out, outer):
        if w['label'] is None:
            continue
        frac = w['value'] / total
        if frac < label_min_frac_usr:
            continue
        x, y = wedgeCenter(wdg, r_out + 0.06)
        ha = 'left' if x >= 0.0 else 'right'
        ax.text(x, y, '%s %.1f%s' % (w['label'], 100.0 * frac, pct_sign), ha = ha, va = 'center', fontsize = 8,
                color = color_ink_secondary)

    # Legend with the group totals
    handles = []
    for w in inner:
        s = '%s: %s (%.1f%s)' % (w['label'], kSUString(w['value']), 100.0 * w['value'] / total, pct_sign)
        handles.append(matplotlib.patches.Patch(facecolor = w['color'], edgecolor = 'none', label = s))
    leg = ax.legend(handles = handles, loc = 'center left', bbox_to_anchor = (1.12, 0.5), frameon = False,
                    fontsize = 9, title = 'Inner ring: groups\nOuter ring: users', title_fontsize = 9)
    leg._legend_box.align = 'left'
    for t in leg.get_texts():
        t.set_color(color_ink)
    leg.get_title().set_color(color_ink_secondary)

    used_frac = q['used'] / total
    ax.set_title('%s\nAllocation %s, %.1f%s used' % (q['title'], kSUString(total), 100.0 * used_frac, pct_sign),
                 fontsize = 11, color = color_ink, loc = 'left')

    fig.savefig(fname, bbox_inches = 'tight')
    plt.close(fig)
    print('Wrote %s.' % (fname))

    return

###################################################################################################

def wedgeCenter(wdg, r):

    ang = np.deg2rad((wdg.theta1 + wdg.theta2) / 2.0)

    return r * np.cos(ang), r * np.sin(ang)

###################################################################################################

# Usage by allocation period, summed over completed quarters. The left panel shows the share of
# the total allocation used in each period (plus the unused and unattributed shares). Since the
# periods have different lengths, the right panel shows the usage rate in each period relative to
# a uniform rate that would exactly use up the allocation.

def plotPeriodSummary(quarters, fname):

    cfg = config.getConfig()
    n_periods = cfg['n_periods']
    labels = [cfg['periods'][p]['label'] for p in range(n_periods)]

    quota = sum([q['quota'] for q in quarters])
    used = [0.0] * n_periods
    rate_num = [0.0] * n_periods
    rate_den = [0.0] * n_periods
    for q in quarters:
        rate_uniform = q['quota'] / q['days']
        for prd in q['periods']:
            p = prd['p']
            used[p] += prd['used']
            rate_num[p] += prd['used']
            rate_den[p] += rate_uniform * prd['days']
    unused = sum([q['unused'] for q in quarters])
    unattributed = sum([q['unattributed'] for q in quarters])

    bar_labels = ['%s period' % (l) for l in labels] + ['Unused']
    bar_values = used + [unused]
    bar_colors = [palette[0]] * n_periods + [color_unattributed]
    if unattributed > 1E-3 * quota:
        bar_labels.append('Unattributed')
        bar_values.append(unattributed)
        bar_colors.append(color_unattributed)
    rates = [rate_num[p] / rate_den[p] for p in range(n_periods)]

    fig, axs = plt.subplots(1, 2, figsize = (11.0, 4.5), gridspec_kw = dict(width_ratios = [len(bar_labels), n_periods]))

    ax = axs[0]
    x = np.arange(len(bar_labels))
    fracs = [100.0 * v / quota for v in bar_values]
    ax.bar(x, fracs, color = bar_colors, width = 0.6)
    for xi, f, v in zip(x, fracs, bar_values):
        ax.text(xi, f, '%.1f%s\n%s' % (f, pct_sign, kSUString(v)), ha = 'center', va = 'bottom', fontsize = 8.5, color = color_ink)
    ax.set_xticks(x)
    ax.set_xticklabels(bar_labels)
    ax.set_ylabel('Share of total allocation (%s)' % (pct_sign))
    ax.set_ylim(0.0, max(fracs) * 1.25)
    ax.set_title('Share of the allocation used per period\n%d quarters, total allocation %s' \
                 % (len(quarters), kSUString(quota)), fontsize = 11, color = color_ink, loc = 'left')

    ax = axs[1]
    x = np.arange(n_periods)
    ax.bar(x, rates, color = palette[0], width = 0.6)
    ax.axhline(1.0, color = color_ink_secondary, lw = 1.0, ls = '--')
    ax.text(-0.45, 1.0, 'uniform rate', ha = 'left', va = 'bottom', fontsize = 8.5, color = color_ink_secondary)
    for xi, r in zip(x, rates):
        ax.text(xi, r, '%.2f' % (r), ha = 'center', va = 'bottom', fontsize = 8.5, color = color_ink)
    ax.set_xticks(x)
    ax.set_xticklabels(['%s period' % (l) for l in labels])
    ax.set_ylabel('Usage rate / uniform rate')
    ax.set_ylim(0.0, max(max(rates), 1.0) * 1.2)
    ax.set_title('Usage rate per period\nrelative to using the allocation evenly', fontsize = 11,
                 color = color_ink, loc = 'left')

    for ax in axs:
        for s in ['top', 'right']:
            ax.spines[s].set_visible(False)
        for s in ['left', 'bottom']:
            ax.spines[s].set_color(color_axis)
        ax.tick_params(colors = color_ink_secondary, labelsize = 9, top = False, right = False)
        ax.tick_params(axis = 'x', length = 0)
        ax.yaxis.label.set_color(color_ink_secondary)
        ax.grid(axis = 'y', color = color_grid, lw = 0.8)
        ax.set_axisbelow(True)

    fig.tight_layout()
    fig.savefig(fname, bbox_inches = 'tight')
    plt.close(fig)
    print('Wrote %s.' % (fname))

    return

###################################################################################################

if __name__ == "__main__":
    main()
