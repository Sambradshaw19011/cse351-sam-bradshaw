"""
Course: CSE 351, week 10
File: functions.py
Author: <your name>

Instructions:

Depth First Search
https://www.youtube.com/watch?v=9RHO6jU--GU

Breadth First Search
https://www.youtube.com/watch?v=86g8jAQug04


Requesting a family from the server:
family_id = 6128784944
data = get_data_from_server('{TOP_API_URL}/family/{family_id}')

Example JSON returned from the server
{
    'id': 6128784944, 
    'husband_id': 2367673859,        # use with the Person API
    'wife_id': 2373686152,           # use with the Person API
    'children': [2380738417, 2185423094, 2192483455]    # use with the Person API
}

Requesting an individual from the server:
person_id = 2373686152
data = get_data_from_server('{TOP_API_URL}/person/{person_id}')

Example JSON returned from the server
{
    'id': 2373686152, 
    'name': 'Stella', 
    'birth': '9-3-1846', 
    'parent_id': 5428641880,   # use with the Family API
    'family_id': 6128784944    # use with the Family API
}


--------------------------------------------------------------------------------------
You will lose 10% if you don't detail your part 1 and part 2 code below

Describe how to speed up part 1

Each recursive call visits one family and follows each spouse's parents.
Sibling branches run concurrently, and a shared request pool fetches people
while those branches continue. Each family and person is requested once.


Describe how to speed up part 2

The search finishes one generation before expanding the next. Workers fetch
families concurrently and start fetching their members as families arrive.


Extra (Optional) 10% Bonus to speed up part 3

The same breadth-first coordinator uses five request workers. Each worker
handles one server request at a time, keeping the request limit at five.

"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from time import sleep

from common import Family, Person, TOP_API_URL, get_data_from_server


def _fetch_record(kind, record_id, record_type):
    url = f'{TOP_API_URL}/{kind}/{record_id}'
    for delay in (0, 0.05, 0.1, 0.2):
        if delay:
            sleep(delay)
        data = get_data_from_server(url)
        if data:
            return record_type(data)
    raise RuntimeError(f'Could not retrieve {kind} {record_id} from {url}')


def _member_ids(family):
    return (family.get_husband(), family.get_wife(), *family.get_children())

# -----------------------------------------------------------------------------
def depth_fs_pedigree(family_id, tree):
    seen_families = set()
    people = {}
    lock = Lock()

    with ThreadPoolExecutor(max_workers=24) as requests:
        def visit(current_id):
            if current_id is None:
                return
            with lock:
                if current_id in seen_families:
                    return
                seen_families.add(current_id)
                family = tree.get_family(current_id)

            if family is None:
                family = requests.submit(_fetch_record, 'family', current_id, Family).result()
                with lock:
                    tree.add_family(family)

            husband_id, wife_id, *children = _member_ids(family)
            with lock:
                for person_id in (husband_id, wife_id, *children):
                    if person_id is not None and person_id not in people:
                        person = tree.get_person(person_id)
                        people[person_id] = person or requests.submit(
                            _fetch_record, 'person', person_id, Person
                        )
                spouses = [people[person_id] for person_id in (husband_id, wife_id)
                           if person_id is not None]

            parent_ids = []
            for spouse in spouses:
                person = spouse if isinstance(spouse, Person) else spouse.result()
                if person.get_parentid() is not None:
                    parent_ids.append(person.get_parentid())

            if len(parent_ids) == 2:
                # Run the sibling outside the pool that services requests.
                with ThreadPoolExecutor(max_workers=1) as sibling:
                    branch = sibling.submit(visit, parent_ids[1])
                    visit(parent_ids[0])
                    branch.result()
            elif parent_ids:
                visit(parent_ids[0])

        visit(family_id)
        for person in people.values():
            if not isinstance(person, Person):
                tree.add_person(person.result())


def _breadth_first(family_id, tree, workers):
    frontier = [family_id] if family_id is not None else []
    seen_families = set(frontier)
    with ThreadPoolExecutor(max_workers=workers) as requests:
        while frontier:
            family_requests = []
            families = []
            for current_id in frontier:
                family = tree.get_family(current_id)
                if family is None:
                    family_requests.append(
                        requests.submit(_fetch_record, 'family', current_id, Family)
                    )
                else:
                    families.append(family)

            person_requests = {}

            def fetch_members(family):
                for person_id in _member_ids(family):
                    if (person_id is not None and person_id not in person_requests
                            and not tree.does_person_exist(person_id)):
                        person_requests[person_id] = requests.submit(
                            _fetch_record, 'person', person_id, Person
                        )

            for family in families:
                fetch_members(family)
            for request in as_completed(family_requests):
                family = request.result()
                tree.add_family(family)
                families.append(family)
                fetch_members(family)
            for request in as_completed(person_requests.values()):
                tree.add_person(request.result())

            frontier = []
            for family in families:
                for spouse_id in (family.get_husband(), family.get_wife()):
                    spouse = tree.get_person(spouse_id)
                    if spouse is not None:
                        parent_id = spouse.get_parentid()
                        if parent_id is not None and parent_id not in seen_families:
                            seen_families.add(parent_id)
                            frontier.append(parent_id)


def breadth_fs_pedigree(family_id, tree):
    _breadth_first(family_id, tree, 24)


def breadth_fs_pedigree_limit5(family_id, tree):
    _breadth_first(family_id, tree, 5)
