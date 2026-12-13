###################################################################################################
#
# This file is part of the HPC allocator code for the UMD astronomy department
#
# (c) Benedikt Diemer
#
###################################################################################################

# One-off script that repairs the quarter yaml files for a bug in run.py (fixed in Dec 2026). At
# each period transition, a group or user whose cumulative usage had not increased since the start
# of the old period was assigned its cumulative start value as the usage in that period, instead of
# zero. The script must be run from the exec directory (like run.py), and not while run.py is
# running. By default it only prints the changes; with -apply, it backs up the yaml files to
# _backup/ and writes the corrected versions.
#
# Corrections:
#
# 1) Periods followed by another period in the same quarter: the true usage is the start value of
#    the next period minus the start value of the period. This is exact.
# 2) Final periods of past quarters: if the recorded usage equals the (non-zero) start value, the
#    true usage was zero.
# 3) Q2 2026 final period: the runs on 2026/07/01 and 07/02 crashed after saving group data that
#    had already been reset for the new quarter, so the 07/02 16:56 run assigned every group its
#    start value. The true usage is taken from the backup _backup/2026_07_02 (last updated in the
#    06/30 run), which agrees with log_2026_06_30_06_00.txt. For diemer-prj and dphamil-prj, the
#    backup was already corrupted; the group totals are taken from the log and the user values are
#    set to zero.
# 4) As a result of 3), miller-prj received a spurious penalty of 198.0 kSU at the start of Q3 2026.
#    The penalty and allocation are corrected.

import argparse
import datetime
import glob
import os
import shutil
import yaml

import config

###################################################################################################

# Q2 2026 final period: group usage and non-zero user usage at the last successful update (06/30)
q2_2026_file = 'quarter_02_2026_2.yaml'
q2_2026_final = {
    'creynold-prj': (0.0, {}),
    'dcr-prj':      (0.0, {}),
    'diemer-prj':   (16800.0, {}),
    'dphamil-prj':  (0.0, {}),
    'jsunshin-prj': (0.0, {}),
    'kempton-prj':  (521390.0, {'asavel': 521388.7}),
    'lkolokol-prj': (0.0, {'jmck05': 0.1}),
    'miller-prj':   (267100.0, {'dittmann': 267103.9}),
    'mwm-prj':      (2520.0, {'csmit103': 2515.9, 'efromont': 11.8}),
    'qye-prj':      (72900.0, {'qye': 72894.9}),
    'ricotti-prj':  (30610.0, {'bnowicki': 31.3, 'kyding': 30578.4}),
    'semoran-prj':  (0.0, {}),
}

# The spurious penalty for miller-prj in Q3 2026, period 0
q3_2026_file = 'quarter_03_2026_3.yaml'
q3_2026_penalty_grp = 'miller-prj'

###################################################################################################

def main():

    parser = argparse.ArgumentParser(description = 'Repair quarter yaml files.')
    parser.add_argument('-apply', default = False, action = 'store_true', help = 'Write changes')
    args = parser.parse_args()

    cfg = config.getConfig()
    n_periods = cfg['n_periods']

    files = sorted(glob.glob(os.path.join(cfg['yaml_dir'], 'quarter_*.yaml')))
    changed_files = {}

    for fn in files:

        pFile = open(fn, 'r')
        dic_q = yaml.safe_load(pFile)
        pFile.close()
        prds = dic_q['periods']
        bname = os.path.basename(fn)
        n_changes = 0

        def setValue(d, key, val, label):
            nonlocal n_changes
            if abs(d[key] - val) > 1E-3:
                print('    %-24s %-12s %12.1f -> %12.1f' % (label, key, d[key], val))
                d[key] = val
                n_changes += 1
            return

        print('%s' % (bname))
        for p in sorted(prds.keys()):

            grps = prds[p]['groups']
            nxt = prds.get(p + 1, None)
            is_past_final = ((nxt is None) and (p == n_periods - 1))
            is_q2_2026_final = ((bname == q2_2026_file) and (p == n_periods - 1))

            for grp in grps:

                g = grps[grp]

                # Correction 1
                if (nxt is not None) and (grp in nxt['groups']):
                    g_nxt = nxt['groups'][grp]
                    setValue(g, 'su_usage', max(g_nxt['su_usage_start'] - g['su_usage_start'], 0.0),
                             'p%d %s' % (p, grp))
                    for usr in g['users']:
                        u = g['users'][usr]
                        if usr in g_nxt['users']:
                            u_nxt = g_nxt['users'][usr]
                            setValue(u, 'su_usage', max(u_nxt['su_usage_start'] - u['su_usage_start'], 0.0),
                                     'p%d %s/%s' % (p, grp, usr))
                        elif (u['su_usage_start'] > 0.0) and (u['su_usage'] == u['su_usage_start']):
                            setValue(u, 'su_usage', 0.0, 'p%d %s/%s' % (p, grp, usr))

                # Correction 2
                elif is_past_final and (not is_q2_2026_final):
                    if (g['su_usage_start'] > 0.0) and (g['su_usage'] == g['su_usage_start']):
                        setValue(g, 'su_usage', 0.0, 'p%d %s' % (p, grp))
                    for usr in g['users']:
                        u = g['users'][usr]
                        if (u['su_usage_start'] > 0.0) and (u['su_usage'] == u['su_usage_start']):
                            setValue(u, 'su_usage', 0.0, 'p%d %s/%s' % (p, grp, usr))

                # Correction 3
                if is_q2_2026_final:
                    if not grp in q2_2026_final:
                        raise Exception('Group %s not found in Q2 2026 corrections.' % (grp))
                    su_grp, su_usrs = q2_2026_final[grp]
                    setValue(g, 'su_usage', su_grp, 'p%d %s' % (p, grp))
                    for usr in g['users']:
                        setValue(g['users'][usr], 'su_usage', su_usrs.get(usr, 0.0), 'p%d %s/%s' % (p, grp, usr))

                # Correction 4
                if (bname == q3_2026_file) and (p == 0) and (grp == q3_2026_penalty_grp):
                    setValue(g, 'penalty_old', 0.0, 'p%d %s' % (p, grp))
                    setValue(g, 'alloc', prds[p]['su_alloc'] * g['weight_frac'], 'p%d %s' % (p, grp))
                    if g['penalty_new'] != 0.0:
                        raise Exception('Expected zero new penalty for %s in Q3 2026.' % (grp))

        print('    %d changes.' % (n_changes))
        if n_changes > 0:
            changed_files[fn] = dic_q

    if not args.apply:
        print('Dry run, no files written. Use -apply to write changes.')
        return

    bkp_dir = '_backup/%s_fix_history/yaml/' % (datetime.date.today().strftime('%Y_%m_%d'))
    os.makedirs(bkp_dir, exist_ok = True)
    for fn in changed_files:
        shutil.copy2(fn, bkp_dir)
        output_file = open(fn, 'w')
        yaml.dump(changed_files[fn], output_file)
        output_file.close()
        print('Wrote %s (backup in %s).' % (fn, bkp_dir))

    return

###################################################################################################

if __name__ == "__main__":
    main()
