import os
import tempfile
import unittest

from src.models.db_manager import DatabaseManager


class ProjectHierarchyTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'ledger.db'))
        self.project_id = self.db.save_project(None, {
            'project_name': '测试项目', 'project_code': 'TEST',
            'land_area': '100', 'total_building_area': '1000', 'above_ground_area': '700',
            'underground_area': '300', 'floor_area': '700', 'saleable_area': '800',
            'unsaleable_area': '200', 'remark': '',
        })

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def test_summary_and_pending_are_calculated_from_normal_periods(self):
        areas = {
            'land_area': '40', 'total_building_area': '400', 'above_ground_area': '280',
            'underground_area': '120', 'floor_area': '280', 'saleable_area': '320', 'unsaleable_area': '80',
        }
        validated = self.db.validate_period_areas(self.project_id, areas)
        self.db.execute_write(
            '''INSERT INTO project_period(project_id, project_name, project_code, period_name, period_code, project_period_code,
               land_area, total_building_area, above_ground_area, underground_area, floor_area, saleable_area, unsaleable_area)
               VALUES (?, '测试项目', 'TEST', '一期', 'P1', 'TEST-P1', ?, ?, ?, ?, ?, ?, ?)''',
            (self.project_id, *[str(validated[key]) for key in validated]),
        )
        self.db.execute_write(
            '''INSERT INTO project_period(project_id, project_name, project_code, period_name, period_code, project_period_code,
               is_virtual_cross_period, land_area, total_building_area)
               VALUES (?, '测试项目', 'TEST', '跨期', 'KQ', 'TEST-KQ', 1, 999, 999)''', (self.project_id,),
        )
        summary = self.db.get_project_summary(self.project_id)
        self.assertEqual(str(summary['existing']['total_building_area']), '400.00')
        self.assertEqual(str(summary['pending']['total_building_area']), '600.00')
        self.assertEqual(str(summary['far']), '7.0000')

    def test_invalid_balance_and_excess_are_rejected(self):
        bad = {'land_area': '1', 'total_building_area': '10', 'above_ground_area': '5', 'underground_area': '4', 'floor_area': '5', 'saleable_area': '8', 'unsaleable_area': '2'}
        with self.assertRaisesRegex(ValueError, '总建筑面积'):
            self.db.validate_period_areas(self.project_id, bad)
        excess = {'land_area': '101', 'total_building_area': '1000', 'above_ground_area': '700', 'underground_area': '300', 'floor_area': '700', 'saleable_area': '800', 'unsaleable_area': '200'}
        with self.assertRaisesRegex(ValueError, '超过项目待建余额'):
            self.db.validate_period_areas(self.project_id, excess)

    def test_project_can_be_saved_before_all_area_metrics_are_filled(self):
        project_id = self.db.save_project(None, {
            'project_name': '待补指标项目', 'project_code': 'PEND',
            'land_area': '100', 'total_building_area': '', 'above_ground_area': '',
            'underground_area': '', 'floor_area': '', 'saleable_area': '',
            'unsaleable_area': '', 'remark': '',
        })
        project = self.db.get_project(project_id)
        self.assertEqual(float(project['land_area']), 100)
        self.assertIsNone(project['total_building_area'])


if __name__ == '__main__':
    unittest.main()
