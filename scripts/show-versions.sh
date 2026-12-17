#!/bin/bash
# =============================================================================
# Show Current Template Versions
# Displays the current versions of all templates and bundle releases
# =============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

echo "=========================================="
echo "Midaz CloudFormation Versions"
echo "=========================================="
echo ""

# Show individual template versions
echo "📦 Individual Template Versions"
echo "--------------------------------"

if [ -z "$(git -C "$PROJECT_DIR" tag -l 2>/dev/null)" ]; then
    echo "  (no tags found locally, run: git fetch --tags)"
fi

PROJECT_DIR="$PROJECT_DIR" python3 << 'EOF'
import os
import re
import subprocess

project = os.environ['PROJECT_DIR']
out = subprocess.run(['git', '-C', project, 'tag', '-l'], capture_output=True, text=True)
tags = out.stdout.split() if out.returncode == 0 else []

def latest(name):
    pat = re.compile('^' + re.escape(name) + r'-v(\d+)\.(\d+)\.(\d+)$')
    found = [tuple(int(g) for g in m.groups()) for m in map(pat.match, tags) if m]
    return '.'.join(map(str, max(found))) if found else '0.0.0'

def yamls(directory):
    if not os.path.isdir(directory):
        return []
    return sorted(f[:-5] for f in os.listdir(directory)
                  if f.endswith('.yaml') and os.path.isfile(os.path.join(directory, f)))

# Core templates
templates = {t: latest(t) for t in yamls(os.path.join(project, 'templates'))}
if templates:
    print("  Core templates:")
    max_len = max(len(t) for t in templates)
    for template, version in sorted(templates.items()):
        tag = "(not released)" if version == "0.0.0" else f"{template}-v{version}"
        print(f"    {template:<{max_len+2}} {version:<10} {tag}")

# Product templates
products_dir = os.path.join(project, 'products')
products = sorted(d for d in os.listdir(products_dir)
                  if os.path.isdir(os.path.join(products_dir, d))) if os.path.isdir(products_dir) else []
for product in products:
    ptemplates = {t: latest(f"{product}-{t}") for t in yamls(os.path.join(products_dir, product))}
    print(f"\n  Product: {product}")
    if ptemplates:
        max_len = max(len(t) for t in ptemplates)
        for template, version in sorted(ptemplates.items()):
            tag = "(not released)" if version == "0.0.0" else f"{product}-{template}-v{version}"
            print(f"    {template:<{max_len+2}} {version:<10} {tag}")
EOF

echo ""

# Show bundle releases from git tags
echo "🎁 Bundle Releases (Marketplace)"
echo "---------------------------------"

BUNDLE_TAGS=$(git -C "$PROJECT_DIR" tag -l "release-v*" --sort=-v:refname 2>/dev/null | head -5)

if [ -n "$BUNDLE_TAGS" ]; then
    for TAG in $BUNDLE_TAGS; do
        VERSION="${TAG#release-v}"
        DATE=$(git -C "$PROJECT_DIR" log -1 --format=%ai "$TAG" 2>/dev/null | cut -d' ' -f1)
        echo "  v$VERSION  ($DATE)  MPS3KeyPrefix=releases/v$VERSION/"
    done
else
    echo "  (no bundle releases yet)"
fi

echo ""
echo "=========================================="
echo "Usage"
echo "=========================================="
echo ""
echo "🔹 For AWS Marketplace (recommended):"
echo "   Use bundle releases for stable, tested versions"
echo "   MPS3KeyPrefix=releases/v1.0.0/"
echo ""
echo "🔹 For Development/Testing:"
echo "   Override individual template versions"
echo "   VPCTemplateVersion=v1.2.0"
echo "   EKSTemplateVersion=v2.0.0"
echo ""
echo "🔹 To release new versions:"
echo "   1. Commit with conventional commits:"
echo "      feat(vpc): add feature  → minor bump"
echo "      fix(eks): fix bug       → patch bump"
echo "      feat!: breaking change  → major bump"
echo ""
echo "   2. Push to main → auto-release individual templates"
echo ""
echo "   3. Run 'Release Bundle' workflow → create Marketplace bundle"
echo ""
