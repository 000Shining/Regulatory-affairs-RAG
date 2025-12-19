#!/usr/bin/env python3
"""
Update HTML Templates - Replace CDN Links with Local Resources
This script updates all HTML templates to use locally hosted resources
"""

import os
import re
import logging
from pathlib import Path

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(levelname)s: %(message)s'
)
logger = logging.getLogger(__name__)

# CDN to Local mappings
REPLACEMENTS = {
    # Tailwind CSS
    r'<script src="https://cdn\.tailwindcss\.com"></script>': 
        '<link rel="stylesheet" href="/static/css/tailwind.min.css">',
    
    # Google Fonts (Inter)
    r'<link rel="preconnect" href="https://fonts\.googleapis\.com">.*?'
    r'<link href="https://fonts\.googleapis\.com/css2\?family=Inter:wght@300;400;500;600;700&display=swap" rel="stylesheet">':
        '<link rel="stylesheet" href="/static/css/fonts.css">',
    
    # Font Awesome
    r'<link rel="stylesheet" href="https://cdnjs\.cloudflare\.com/ajax/libs/font-awesome/6\.4\.0/css/all\.min\.css">':
        '<link rel="stylesheet" href="/static/css/fontawesome.min.css">',
    
    # Chart.js
    r'<script src="https://cdn\.jsdelivr\.net/npm/chart\.js@4\.4\.0/dist/chart\.umd\.min\.js"></script>':
        '<script src="/static/js/chart.min.js"></script>',
    
    # Marked.js
    r'<script src="https://cdnjs\.cloudflare\.com/ajax/libs/marked/9\.1\.6/marked\.min\.js"></script>':
        '<script src="/static/js/marked.min.js"></script>',
}

# Remove these lines completely
REMOVE_LINES = [
    r'<link rel="preconnect" href="https://fonts\.googleapis\.com">',
    r'<link rel="preconnect" href="https://fonts\.gstatic\.com" crossorigin>',
]

def update_html_file(filepath):
    """Update a single HTML file with local resource links"""
    try:
        logger.info(f"Processing: {filepath}")
        
        # Read file
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
        
        original_content = content
        changes_made = 0
        
        # Remove unnecessary lines
        for pattern in REMOVE_LINES:
            if re.search(pattern, content):
                content = re.sub(pattern + r'\s*\n?', '', content, flags=re.MULTILINE)
                changes_made += 1
                logger.debug(f"  Removed: {pattern[:50]}...")
        
        # Replace CDN links with local links
        for cdn_pattern, local_replacement in REPLACEMENTS.items():
            matches = re.findall(cdn_pattern, content, flags=re.DOTALL | re.MULTILINE)
            if matches:
                content = re.sub(cdn_pattern, local_replacement, content, flags=re.DOTALL | re.MULTILINE)
                changes_made += len(matches)
                logger.debug(f"  Replaced {len(matches)} CDN link(s) with local")
        
        # Only write if changes were made
        if content != original_content:
            # Backup original file
            backup_path = str(filepath) + '.backup'
            with open(backup_path, 'w', encoding='utf-8') as f:
                f.write(original_content)
            logger.debug(f"  Backup saved: {backup_path}")
            
            # Write updated content
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(content)
            
            logger.info(f"  ✓ Updated ({changes_made} changes)")
            return True
        else:
            logger.info(f"  No changes needed")
            return False
            
    except Exception as e:
        logger.error(f"  ✗ Error: {str(e)}")
        return False

def main():
    """Main function to update all HTML templates"""
    logger.info("=" * 60)
    logger.info("HTML Template Updater - CDN to Local Resources")
    logger.info("=" * 60)
    logger.info("")
    
    # Find templates directory
    templates_dir = Path('templates')
    
    if not templates_dir.exists():
        logger.error("Templates directory not found!")
        logger.error("Please run this script from the project root directory.")
        return
    
    # Get all HTML files
    html_files = list(templates_dir.glob('*.html'))
    
    if not html_files:
        logger.warning("No HTML files found in templates directory")
        return
    
    logger.info(f"Found {len(html_files)} HTML files to process")
    logger.info("")
    
    # Process each file
    updated_count = 0
    for html_file in html_files:
        if update_html_file(html_file):
            updated_count += 1
    
    logger.info("")
    logger.info("=" * 60)
    logger.info(f"Summary: {updated_count}/{len(html_files)} files updated")
    logger.info("=" * 60)
    logger.info("")
    
    if updated_count > 0:
        logger.info("✓ Updates completed successfully!")
        logger.info("")
        logger.info("Backups saved with .backup extension")
        logger.info("To restore a file: mv templates/filename.html.backup templates/filename.html")
        logger.info("")
        logger.info("Next steps:")
        logger.info("1. Verify static resources exist:")
        logger.info("   ls -lh static/css/ static/js/ static/fonts/")
        logger.info("2. Restart Flask application:")
        logger.info("   python app.py")
        logger.info("3. Test in browser (check Network tab in DevTools)")
        logger.info("4. Verify no CDN requests are being made")
    else:
        logger.info("All files are already up to date!")
    
    logger.info("")

if __name__ == '__main__':
    main()