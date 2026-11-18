import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from analysis import predictions as p  # noqa: E402

PLAYER = {'class': 'player', 'observed': True, 'confidence': .9, 'bbox_px': [100, 200, 130, 290],
          'footpoint_px': [115.0, 288.5], 'center_px': None, 'support_state': 'ground', 'field_xy': [0.4, 0.6],
          'field_unit': 'pitch-normalized', 'calibration_id': 'q1-seg3', 'estimate_field_xy': None,
          'local_track_id': 'T1', 'team': 'unknown'}
BALL = {'class': 'ball', 'observed': True, 'confidence': .5, 'bbox_px': [500, 300, 506, 306], 'footpoint_px': None,
        'center_px': [503.0, 303.0], 'support_state': 'airborne', 'field_xy': None, 'field_unit': None,
        'calibration_id': 'q1-seg3', 'estimate_field_xy': [0.5, 0.5], 'local_track_id': None, 'team': None}
RUN = {'schema_version': p.SCHEMA_VERSION, 'video_path': 'video/x.mp4', 'quarter': 1, 'width': 1280, 'height': 720,
       'time_base': '1/12800', 'frame_ticks': 512, 'model_version': 'm', 'preprocess_version': 'p',
       'calibration_version': 'c', 'tracker_version': 't',
       'frames': [{'decoded_pts_ticks': 512 * 600, 'frame_index': 600, 'objects': [PLAYER, BALL]}]}


def run_with(**obj_changes):
    r = copy.deepcopy(RUN)
    r['frames'][0]['objects'][0].update(obj_changes)
    return r


class PredictionSchemaTests(unittest.TestCase):
    def test_valid_example_passes(self):
        self.assertEqual(p.validate(RUN), [])

    def test_seconds_instead_of_ticks_rejected(self):
        r = copy.deepcopy(RUN); r['frames'][0]['decoded_pts_ticks'] = 24.0
        self.assertTrue(p.validate(r))

    def test_frame_index_must_match_pts(self):
        r = copy.deepcopy(RUN); r['frames'][0]['frame_index'] = 601
        self.assertTrue(any('frame_index' in e for e in p.validate(r)))

    def test_meters_rejected_until_dimensions_confirmed(self):
        self.assertTrue(any('단위' in e for e in p.validate(run_with(field_unit='m'))))

    def test_airborne_object_cannot_have_ground_field_xy(self):
        r = copy.deepcopy(RUN); r['frames'][0]['objects'][1].update(field_xy=[.5, .5], field_unit='pitch-normalized')
        self.assertTrue(any('공중' in e for e in p.validate(r)))

    def test_player_field_xy_requires_footpoint(self):
        errs = p.validate(run_with(footpoint_px=None, center_px=[115, 245]))
        self.assertTrue(any('footpoint' in e for e in errs))

    def test_unobserved_object_cannot_carry_observed_coordinates(self):
        self.assertTrue(p.validate(run_with(observed=False)))
        ok = run_with(observed=False, footpoint_px=None, field_xy=None, support_state=None, estimate_field_xy=[.4, .6])
        self.assertEqual(p.validate(ok), [])

    def test_out_of_frame_and_bad_bbox_rejected(self):
        self.assertTrue(p.validate(run_with(footpoint_px=[1400, 10])))
        self.assertTrue(p.validate(run_with(bbox_px=[130, 200, 100, 290])))

    def test_ball_has_no_footpoint_and_duplicate_pts_rejected(self):
        r = copy.deepcopy(RUN); r['frames'][0]['objects'][1]['footpoint_px'] = [503, 306]
        self.assertTrue(p.validate(r))
        r = copy.deepcopy(RUN); r['frames'].append(copy.deepcopy(r['frames'][0]))
        self.assertTrue(any('중복' in e for e in p.validate(r)))


class PersonCandidateTests(unittest.TestCase):
    def test_unassigned_person_candidate_is_valid_without_footpoint(self):
        r = run_with(**{'class': 'person', 'footpoint_px': None, 'support_state': None, 'field_xy': None, 'field_unit': None,
                        'calibration_id': None})
        self.assertEqual(p.validate(r), [])

    def test_unassigned_person_cannot_carry_field_xy(self):
        r = run_with(**{'class': 'person', 'support_state': 'ground'})
        self.assertTrue(any('person' in e for e in p.validate(r)))


if __name__ == '__main__':
    unittest.main()
