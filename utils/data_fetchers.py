"""
Data fetching functions for dropdown lists and autocomplete
"""
import sys
import os

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pymongo import MongoClient
from config.config import Config
import pycountry

class DataFetcher:
    """Fetch data for dropdowns and autocomplete"""
    
    def __init__(self):
        self.client = MongoClient(Config.MONGODB_URI)
        self.db = self.client[Config.DB_NAME]
    
    def get_all_countries(self):
        """
        Get list of all countries in the world
        Returns: List of country dicts with name and code
        """
        countries = []
        for country in pycountry.countries:
            countries.append({
                'name': country.name,
                'code': country.alpha_2,
                'official_name': getattr(country, 'official_name', country.name)
            })
        
        # Sort by name
        countries.sort(key=lambda x: x['name'])
        return countries
    
    def get_collection_list(self):
        """
        Get unique list of collections from database
        Returns: List of collection names (no duplicates)
        """
        # Get from collections metadata table
        collections = list(self.db.collections.find({}, {'name': 1, 'display_name': 1, '_id': 0}))
        
        # Also get any collections from documents that might not be in collections table
        document_collections = self.db.documents.distinct('collection')
        
        # Combine and deduplicate
        collection_set = set()
        collection_list = []
        
        for coll in collections:
            if coll['name'] not in collection_set:
                collection_set.add(coll['name'])
                collection_list.append({
                    'name': coll['name'],
                    'display_name': coll.get('display_name', coll['name'])
                })
        
        for coll_name in document_collections:
            if coll_name and coll_name not in collection_set:
                collection_set.add(coll_name)
                collection_list.append({
                    'name': coll_name,
                    'display_name': coll_name
                })
        
        # Sort by name
        collection_list.sort(key=lambda x: x['name'])
        return collection_list
    
    def get_tag_list(self, search_term=None):
        """
        Get unique list of tags from database
        If search_term provided, return filtered list
        Returns: List of unique tags (no duplicates)
        """
        # Get all tags from documents
        all_tags = []
        documents = self.db.documents.find({'tags': {'$exists': True}}, {'tags': 1})
        
        for doc in documents:
            if 'tags' in doc and isinstance(doc['tags'], list):
                all_tags.extend(doc['tags'])
        
        # Deduplicate
        unique_tags = list(set(all_tags))
        
        # Filter by search term if provided
        if search_term:
            search_lower = search_term.lower()
            unique_tags = [tag for tag in unique_tags if search_lower in tag.lower()]
        
        # Sort alphabetically
        unique_tags.sort()
        return unique_tags
    
    def add_tag_to_list(self, tag):
        """
        Add a new tag to the tag list (store in a tags collection)
        Returns: Success status
        """
        if not tag:
            return False
        
        # Create tags collection if it doesn't exist
        if 'tags' not in self.db.list_collection_names():
            self.db.create_collection('tags')
        
        # Check if tag already exists
        existing = self.db.tags.find_one({'name': tag})
        if not existing:
            self.db.tags.insert_one({
                'name': tag,
                'usage_count': 1
            })
        else:
            # Increment usage count
            self.db.tags.update_one(
                {'name': tag},
                {'$inc': {'usage_count': 1}}
            )
        
        return True
    
    def get_document_types(self):
        """
        Get list of document types
        Returns: List of document types
        """
        return [
            {'value': 'regulation', 'label': 'Regulation'},
            {'value': 'guidance', 'label': 'Guidance Document'},
            {'value': 'manual', 'label': 'User Manual'},
            {'value': 'standard', 'label': 'Technical Standard'},
            {'value': 'submission', 'label': 'Submission Document'},
            {'value': 'other', 'label': 'Other'}
        ]
    
    def get_issuing_authorities(self):
        """
        Get unique list of issuing authorities from database
        Returns: List of issuing authorities
        """
        authorities = self.db.documents.distinct('issuing_authority')
        # Filter out None and empty strings
        authorities = [auth for auth in authorities if auth]
        authorities.sort()
        return authorities
    
    def search_similar_tags(self, query, limit=10):
        """
        Search for similar tags based on query
        Returns: List of matching tags
        """
        if not query:
            return self.get_tag_list()[:limit]
        
        # Get tags that contain the query string
        all_tags = self.get_tag_list()
        query_lower = query.lower()
        
        # First priority: starts with query
        starts_with = [tag for tag in all_tags if tag.lower().startswith(query_lower)]
        
        # Second priority: contains query
        contains = [tag for tag in all_tags if query_lower in tag.lower() and not tag.lower().startswith(query_lower)]
        
        # Combine and limit
        results = starts_with + contains
        return results[:limit]
    
    def close(self):
        """Close database connection"""
        if self.client:
            self.client.close()