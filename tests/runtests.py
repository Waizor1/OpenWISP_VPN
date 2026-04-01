import os
import shutil
import subprocess
import tempfile
import time
import unittest
from urllib import error as urlerror
from urllib import request

import requests
from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    TimeoutException,
)
from selenium.webdriver.chrome.options import Options as ChromiumOptions
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from utils import TestUtilities


class Pretest(TestUtilities, unittest.TestCase):
    """Checks to perform before tests"""

    def _get_expected_worker_pidfiles(self):
        worker_pidfiles = {'celery': ['/opt/openwisp/celery.pid']}
        celery_env = self.docker_compose_get_container_env('celery')
        if celery_env.get('USE_OPENWISP_CELERY_NETWORK') == 'True':
            worker_pidfiles['celery'].append('/opt/openwisp/celery_network.pid')
        if (
            celery_env.get('USE_OPENWISP_FIRMWARE') == 'True'
            and celery_env.get('USE_OPENWISP_CELERY_FIRMWARE') == 'True'
        ):
            worker_pidfiles['celery'].append(
                '/opt/openwisp/celery_firmware_upgrader.pid'
            )
        monitoring_env = self.docker_compose_get_container_env('celery_monitoring')
        if (
            monitoring_env.get('USE_OPENWISP_MONITORING') == 'True'
            and monitoring_env.get('USE_OPENWISP_CELERY_MONITORING') == 'True'
        ):
            worker_pidfiles['celery_monitoring'] = [
                '/opt/openwisp/celery_monitoring.pid',
                '/opt/openwisp/celery_monitoring_checks.pid',
            ]
        return worker_pidfiles

    def test_wait_for_services(self):
        """This test wait for services to be started up.

        Then checks if the openwisp-dashboard login page is reachable.
        Should be called first before calling another test.
        """

        isServiceReachable = False
        max_retries = self.config['services_max_retries']
        delay_retries = self.config['services_delay_retries']
        admin_login_page = f"{self.config['app_url']}/admin/login/"
        for _ in range(1, max_retries):
            try:
                # check if we can reach to admin login page
                # and the page return 200 OK status code
                if request.urlopen(admin_login_page, context=self.ctx).getcode() == 200:
                    isServiceReachable = True
                    break
            except (urlerror.HTTPError, OSError, ConnectionResetError):
                # if error occurred, retry to reach the admin
                # login page after delay_retries second(s)
                time.sleep(delay_retries)
        if not isServiceReachable:
            self.fail('ERROR: openwisp-dashboard login page not reachable!')

        # Ensure all expected celery worker processes are running.
        worker_pidfiles = self._get_expected_worker_pidfiles()
        worker_failure = ''
        for _ in range(0, max_retries):
            failed_workers = []
            for container_name, pidfiles in worker_pidfiles.items():
                are_alive, output = self.docker_compose_pidfiles_are_alive(
                    container_name, pidfiles
                )
                if not are_alive:
                    failed_workers.append(
                        f'{container_name}: {", ".join(pidfiles)} {output}'.strip()
                    )
            if not failed_workers:
                break
            worker_failure = '; '.join(failed_workers)
            # if error occurred, retry to reach the celery workers
            # after delay_retries second(s)
            time.sleep(delay_retries)
        else:
            self.fail(f'All celery workers are not online: {worker_failure}')


class TestServices(TestUtilities, unittest.TestCase):
    _chromium_profile_dirs = []

    @property
    def failureException(self):
        TestServices.failed_test = True
        return super().failureException

    @classmethod
    def _build_chromium_options(cls):
        profile_dir = tempfile.mkdtemp(prefix='openwisp-selenium-')
        cls._chromium_profile_dirs.append(profile_dir)
        options = ChromiumOptions()
        options.page_load_strategy = 'eager'
        options.add_argument('--ignore-certificate-errors')
        options.add_argument('--remote-debugging-port=0')
        options.add_argument(f'--user-data-dir={profile_dir}')
        if cls.config['headless']:
            options.add_argument('--headless=new')
        options.set_capability('goog:loggingPrefs', {'browser': 'ALL'})
        return options

    def assert_console_clean(self, reload_current_page=True):
        """Retry the known transient notification websocket race once warmed up."""
        max_retries = self.config['services_max_retries']
        delay_retries = self.config['services_delay_retries']
        current_url = self.base_driver.current_url
        last_errors = []
        for attempt in range(max_retries):
            time.sleep(1)
            errors = self.console_error_check()
            if not errors:
                return
            last_errors = errors
            if (
                not reload_current_page
                or not self.is_only_transient_notification_websocket_errors(errors)
                or attempt == max_retries - 1
            ):
                break
            time.sleep(delay_retries)
            self.clear_console_logs()
            self._open_url(current_url)
        self.assertEqual([], last_errors)

    @classmethod
    def _cleanup_chromium_profile_dirs(cls):
        for profile_dir in cls._chromium_profile_dirs:
            shutil.rmtree(profile_dir, ignore_errors=True)
        cls._chromium_profile_dirs = []

    @classmethod
    def setUpClass(cls):
        cls.failed_test = False
        cls._chromium_profile_dirs = []
        # Django Test Setup
        if cls.config['load_init_data']:
            test_data_file = os.path.join(
                os.path.dirname(os.path.realpath(__file__)), 'data.py'
            )
            entrypoint = "python manage.py shell --command='import data; data.setup()'"
            cmd = subprocess.Popen(
                [
                    'docker',
                    'compose',
                    'run',
                    '--rm',
                    '--entrypoint',
                    entrypoint,
                    '--volume',
                    f'{test_data_file}:/opt/openwisp/data.py',
                    'dashboard',
                ],
                universal_newlines=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cls.root_location,
            )
            output, error = map(str, cmd.communicate())
            with open(cls.config['logs_file'], 'w') as logs_file:
                logs_file.write(output)
                logs_file.write(error)
            subprocess.run(
                ['docker', 'compose', 'up', '--detach'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=cls.root_location,
            )
        # Create base drivers (Firefox)
        if cls.config['driver'] == 'firefox':
            profile = webdriver.FirefoxProfile()
            profile.accept_untrusted_certs = True
            options = webdriver.FirefoxOptions()
            options.set_capability("loggingPrefs", {'browser': 'ALL'})
            if cls.config['headless']:
                options.add_argument('-headless')
            cls.base_driver = webdriver.Firefox(
                options=options,
                service_log_path='/tmp/geckodriver_base_driver.log',
                firefox_profile=profile,
            )
            cls.second_driver = webdriver.Firefox(
                options=options,
                service_log_path='/tmp/geckodriver_second_driver.log',
                firefox_profile=profile,
            )
        # Create base drivers (Chromium)
        if cls.config['driver'] == 'chromium':
            try:
                cls.base_driver = webdriver.Chrome(
                    options=cls._build_chromium_options()
                )
                cls.second_driver = webdriver.Chrome(
                    options=cls._build_chromium_options()
                )
            except Exception:
                for driver_name in ('base_driver', 'second_driver'):
                    driver = getattr(cls, driver_name, None)
                    if driver:
                        driver.quit()
                cls._cleanup_chromium_profile_dirs()
                raise
        for driver in (cls.base_driver, cls.second_driver):
            driver.set_page_load_timeout(60)
            driver.set_window_size(1366, 768)

    @classmethod
    def tearDownClass(cls):
        for resource_link in cls.objects_to_delete:
            try:
                cls._delete_object(resource_link)
            except (NoSuchElementException, TimeoutException):
                print(f'Unable to delete resource at: {resource_link}')
        for driver_name in ('second_driver', 'base_driver'):
            driver = getattr(cls, driver_name, None)
            if driver:
                driver.quit()
        cls._cleanup_chromium_profile_dirs()
        if cls.failed_test and cls.config['logs']:
            cmd = subprocess.Popen(
                ['docker', 'compose', 'logs'],
                universal_newlines=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cls.root_location,
            )
            output, _ = map(str, cmd.communicate())
            print(f'One of the containers are down!\nOutput:\n{output}')

    @classmethod
    def _delete_object(cls, resource_link):
        """Takes URL for location to delete."""
        if resource_link.endswith('/add/'):
            return
        delete_link = resource_link.replace('/change/', '/delete/')
        cls.base_driver.get(delete_link)
        WebDriverWait(cls.base_driver, 10).until(
            lambda current_driver: current_driver.find_elements(
                By.XPATH,
                (
                    '//form[.//input[@name="post" and @value="yes"]]'
                    '//input[@type="submit"]'
                ),
            )
        )
        cls.base_driver.find_element(
            By.XPATH,
            '//form[.//input[@name="post" and @value="yes"]]//input[@type="submit"]',
        ).click()

    def test_topology_graph(self):
        path = '/admin/topology/topology'
        label = 'automated-selenium-test-02'
        self.login()
        self.create_network_topology(label)
        self.get_resource(label, path, select_field='field-label')
        # Click on "Visualize topology graph" button
        try:
            WebDriverWait(self.base_driver, 2).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, 'input.visualizelink'))
            )
        except TimeoutException:
            self.fail('Topology visualize button not found.')
        else:
            self.base_driver.find_element(
                By.CSS_SELECTOR, 'input.visualizelink'
            ).click()
        # Click on sidebar handle
        try:
            WebDriverWait(self.base_driver, 2).until(
                EC.presence_of_element_located(
                    (By.CSS_SELECTOR, 'button.sideBarHandle')
                )
            )
        except TimeoutException:
            self.fail('Topology visualize button not found.')
        else:
            self.base_driver.find_element(
                By.CSS_SELECTOR, 'button.sideBarHandle'
            ).click()
        # Verify topology label
        try:
            WebDriverWait(self.base_driver, 2).until(
                EC.visibility_of_element_located((By.CSS_SELECTOR, '.njg-valueLabel'))
            )
        except TimeoutException:
            self.fail('Topology visualize button not found.')
        else:
            self.assertEqual(
                self.base_driver.find_element(
                    By.CSS_SELECTOR, '.njg-valueLabel'
                ).text.lower(),
                label,
            )
        self.assertEqual(len(self.console_error_check()), 0)
        self.action_on_resource(label, path, 'delete_selected')
        self.assertNotIn('<li>Nodes: ', self.base_driver.page_source)
        self.action_on_resource(label, path, 'update_selected')

        self.action_on_resource(label, path, 'delete_selected')
        self._wait_for_element()
        self.assertIn('<li>Nodes: ', self.base_driver.page_source)

    def test_admin_login(self):
        self.login()
        self.login(driver=self.second_driver)
        try:
            self.base_driver.find_element(By.CLASS_NAME, 'logout')
            self.second_driver.find_element(By.CLASS_NAME, 'logout')
        except NoSuchElementException:
            message = (
                'Login failed. Credentials used were username: '
                f"{self.config['username']} & Password: {self.config['password']}"
            )
            self.fail(message)

    def test_device_monitoring_charts(self):
        self.login()
        self._wait_for_element()
        self.get_resource('test-device', '/admin/config/device/')
        self._wait_for_element()
        self.base_driver.find_element(By.CSS_SELECTOR, 'ul.tabs li.charts').click()
        try:
            WebDriverWait(self.base_driver, 3).until(EC.alert_is_present())
        except TimeoutException:
            # No alert means that the request to fetch
            # monitoring charts was successful.
            pass
        else:
            # When the request to fetch monitoring charts fails,
            # an error is shown.
            self.fail('An alert was found on the device chart page.')

    def test_default_topology(self):
        self.login()
        self._wait_for_element()
        self.get_resource('test-device', '/admin/topology/topology/')

    def test_create_prefix_users(self):
        self.login()
        self.ensure_admin_organization_context()
        prefix_objname = f'automated-prefix-test-{int(time.time())}'
        # Create prefix users
        self.base_driver.get(
            f"{self.config['app_url']}/admin/openwisp_radius/radiusbatch/add/"
        )
        self._wait_for_element()
        self.base_driver.find_element(By.NAME, 'strategy').find_element(
            By.XPATH, '//option[@value="prefix"]'
        ).click()
        self.select_admin_autocomplete_option('organization', 'default')
        self.base_driver.find_element(By.NAME, 'name').send_keys(prefix_objname)
        self.base_driver.find_element(By.NAME, 'prefix').send_keys('automated-prefix')
        self.base_driver.find_element(By.NAME, 'number_of_users').send_keys('1')
        self._click_save_btn()
        WebDriverWait(self.base_driver, 10).until(
            lambda current_driver: '/admin/openwisp_radius/radiusbatch/add/'
            not in current_driver.current_url
            or current_driver.find_elements(By.CSS_SELECTOR, '.errorlist li')
        )
        if '/admin/openwisp_radius/radiusbatch/add/' in self.base_driver.current_url:
            errors = [
                error.text
                for error in self.base_driver.find_elements(
                    By.CSS_SELECTOR, '.errorlist li'
                )
            ]
            self.fail(f'Radius batch form submission failed: {errors}')
        # Check PDF available
        self._wait_for_element()
        batch_change_url = WebDriverWait(self.base_driver, 10).until(
            lambda current_driver: next(
                (
                    link.get_property('href')
                    for link in current_driver.find_elements(
                        By.XPATH, f'//a[normalize-space()="{prefix_objname}"]'
                    )
                    if '/change/' in (link.get_property('href') or '')
                ),
                None,
            )
        )
        self.base_driver.get(batch_change_url)
        self._wait_for_element()
        self.objects_to_delete.append(self.base_driver.current_url)
        prefix_pdf_file_path = (
            WebDriverWait(self.base_driver, 10)
            .until(
                lambda current_driver: current_driver.find_elements(
                    By.ID, 'downloadpdflink'
                )
            )[0]
            .get_property('href')
        )
        cookie_header = '; '.join(
            f"{cookie['name']}={cookie['value']}"
            for cookie in self.base_driver.get_cookies()
        )
        reqHeader = {'Cookie': cookie_header}
        curlRequest = request.Request(prefix_pdf_file_path, headers=reqHeader)
        try:
            if request.urlopen(curlRequest, context=self.ctx).getcode() != 200:
                raise ValueError
        except (urlerror.HTTPError, OSError, ConnectionResetError, ValueError) as error:
            self.fail(f'Cannot download PDF file: {error}')

    def test_console_errors(self):
        superuser_name = f"test_superuser2-{int(time.time())}"
        url_list = [
            '/admin/',
            '/admin/geo/location/add/',
            '/accounts/password/reset/',
            '/admin/config/device/add/',
            '/admin/config/template/add/',
            '/admin/openwisp_radius/radiuscheck/add/',
            '/admin/openwisp_radius/radiusgroup/add/',
            '/admin/openwisp_radius/radiusbatch/add/',
            '/admin/openwisp_radius/nas/add/',
            '/admin/openwisp_radius/radiusreply/',
            '/admin/geo/floorplan/add/',
            '/admin/topology/link/add/',
            '/admin/topology/node/add/',
            '/admin/topology/topology/add/',
            '/admin/pki/ca/add/',
            '/admin/pki/cert/add/',
            '/admin/openwisp_users/user/add/',
            '/admin/firmware_upgrader/build/',
            '/admin/firmware_upgrader/build/add/',
            '/admin/firmware_upgrader/category/',
            '/admin/firmware_upgrader/category/add/',
        ]
        change_form_list = [
            ['automated-selenium-location01', '/admin/geo/location/'],
            ['users', '/admin/openwisp_radius/radiusgroup/'],
            ['default-management-vpn', '/admin/config/template/'],
            ['default', '/admin/config/vpn/'],
            ['default', '/admin/pki/ca/'],
            ['default', '/admin/pki/cert/'],
            ['default', '/admin/openwisp_users/organization/'],
            [superuser_name, '/admin/openwisp_users/user/'],
        ]
        self.login()
        self.create_mobile_location('automated-selenium-location01')
        self.create_superuser(f'{superuser_name}@example.com', superuser_name)
        self.clear_console_logs()
        # url_list tests
        for url in url_list:
            self.clear_console_logs()
            self._open_url(url)
            self.assert_console_clean()
            self.assertIn('OpenWISP', self.base_driver.title)
        # change_form_list tests
        for change_form in change_form_list:
            self.clear_console_logs()
            self.get_resource(change_form[0], change_form[1])
            self.assert_console_clean()
            self.assertIn('OpenWISP', self.base_driver.title)

    def test_websocket_marker(self):
        """Ensures that the websocket service is running correctly.

        This test uses selenium, it creates a new location, sets a map
        marker and checks if the location changed int a second window.
        """
        location_name = 'automated-websocket-selenium-loc01'
        self.login()
        self.login(driver=self.second_driver)
        self.create_mobile_location(location_name)
        self.get_resource(location_name, '/admin/geo/location/')
        self.get_resource(
            location_name, '/admin/geo/location/', driver=self.second_driver
        )
        self.base_driver.find_element(By.NAME, 'is_mobile').click()
        initial_mark = len(
            self.base_driver.find_elements(By.CLASS_NAME, 'leaflet-marker-icon')
        )
        initial_geometry = self.base_driver.find_element(
            By.NAME, 'geometry'
        ).get_attribute('value')
        self.add_mobile_location_point(location_name, driver=self.second_driver)
        WebDriverWait(self.base_driver, 15).until(
            lambda driver: (
                len(driver.find_elements(By.CLASS_NAME, 'leaflet-marker-icon'))
                != initial_mark
            )
            or (
                driver.find_element(By.NAME, 'geometry').get_attribute('value')
                != initial_geometry
            )
        )
        updated_geometry = self.base_driver.find_element(
            By.NAME, 'geometry'
        ).get_attribute('value')
        self.assertTrue(updated_geometry)
        self.assertNotEqual(updated_geometry, initial_geometry)

    def test_add_superuser(self):
        """Create new user to ensure a new user can be added."""
        username = f"test_superuser_{int(time.time())}"
        email = f"{username}@example.com"
        self.login()
        self.create_superuser(email=email, username=username)
        success_message = WebDriverWait(self.base_driver, 20).until(
            EC.visibility_of_element_located((By.CLASS_NAME, 'success'))
        )
        self.assertEqual(
            f'The user “{username}” was changed successfully.',
            success_message.text,
        )

    def test_forgot_password(self):
        """Test forgot password to ensure that postfix is working properly."""
        self.base_driver.get(f"{self.config['app_url']}/accounts/password/reset/")
        reset_form = WebDriverWait(self.base_driver, 10).until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, 'form[action="/accounts/password/reset/"]')
            )
        )
        reset_form.find_element(By.NAME, 'email').send_keys('admin@example.com')
        submit_button = WebDriverWait(self.base_driver, 10).until(
            EC.presence_of_element_located(
                (
                    By.CSS_SELECTOR,
                    'form[action="/accounts/password/reset/"] button[type="submit"]',
                )
            )
        )
        self.base_driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center'});", submit_button
        )
        try:
            submit_button.click()
        except ElementClickInterceptedException:
            self.base_driver.execute_script("arguments[0].click();", submit_button)
        self._wait_for_element()
        self.assertIn(
            'We have sent you an email. If you have not received '
            'it please check your spam folder. Otherwise contact us '
            'if you do not receive it in a few minutes.',
            self.base_driver.page_source,
        )

    def test_celery(self):
        """Ensure celery and celery-beat tasks are registered."""
        expected_output_list = [
            "djcelery_email_send_multiple",
            "openwisp.tasks.radius_tasks",
            "openwisp.tasks.save_snapshot",
            "openwisp.tasks.update_topology",
            "openwisp_controller.config.tasks.change_devices_templates",
            "openwisp_controller.config.tasks.create_vpn_dh",
            "openwisp_controller.config.tasks.invalidate_devicegroup_cache_change",
            "openwisp_controller.config.tasks.invalidate_devicegroup_cache_delete",
            "openwisp_controller.config.tasks.invalidate_vpn_server_devices_cache_change",  # noqa: E501
            "openwisp_controller.config.tasks.trigger_vpn_server_endpoint",
            "openwisp_controller.config.tasks.update_template_related_config_status",
            "openwisp_controller.connection.tasks.auto_add_credentials_to_devices",
            "openwisp_controller.connection.tasks.launch_command",
            "openwisp_controller.connection.tasks.update_config",
            "openwisp_controller.subnet_division.tasks.provision_extra_ips",
            "openwisp_controller.subnet_division.tasks.provision_subnet_ip_for_existing_devices",  # noqa: E501
            "openwisp_controller.subnet_division.tasks.update_subnet_division_index",
            "openwisp_controller.subnet_division.tasks.update_subnet_name_description",
            "openwisp_firmware_upgrader.tasks.batch_upgrade_operation",
            "openwisp_firmware_upgrader.tasks.create_all_device_firmwares",
            "openwisp_firmware_upgrader.tasks.create_device_firmware",
            "openwisp_firmware_upgrader.tasks.upgrade_firmware",
            "openwisp_monitoring.check.tasks.perform_check",
            "openwisp_monitoring.check.tasks.run_checks",
            "openwisp_monitoring.device.tasks.delete_wifi_clients_and_sessions",
            "openwisp_monitoring.device.tasks.offline_device_close_session",
            "openwisp_monitoring.device.tasks.trigger_device_checks",
            "openwisp_monitoring.device.tasks.write_device_metrics",
            "openwisp_monitoring.device.tasks.handle_disabled_organization",
            "openwisp_monitoring.monitoring.tasks.delete_timeseries",
            "openwisp_monitoring.monitoring.tasks.migrate_timeseries_database",
            "openwisp_monitoring.monitoring.tasks.timeseries_batch_write",
            "openwisp_monitoring.monitoring.tasks.timeseries_write",
            "openwisp_monitoring.monitoring.tasks.delete_timeseries",
            "openwisp_notifications.tasks.delete_ignore_object_notification",
            "openwisp_notifications.tasks.delete_notification",
            "openwisp_notifications.tasks.delete_obsolete_objects",
            "openwisp_notifications.tasks.delete_old_notifications",
            "openwisp_notifications.tasks.ns_organization_created",
            "openwisp_notifications.tasks.ns_organization_user_deleted",
            "openwisp_notifications.tasks.ns_register_unregister_notification_type",
            "openwisp_notifications.tasks.update_org_user_notificationsetting",
            "openwisp_radius.tasks.cleanup_stale_radacct",
            "openwisp_radius.tasks.convert_called_station_id",
            "openwisp_radius.tasks.deactivate_expired_users",
            "openwisp_radius.tasks.delete_old_postauth",
            "openwisp_radius.tasks.delete_old_radacct",
            "openwisp_radius.tasks.delete_old_radiusbatch_users",
            "openwisp_radius.tasks.delete_unverified_users",
            "openwisp_radius.tasks.perform_change_of_authorization",
            "openwisp_radius.tasks.send_login_email",
        ]
        expected_any_output_groups = [
            [
                "openwisp_monitoring.check.tasks.auto_create_check",
                "openwisp_monitoring.check.tasks.auto_create_config_check",
                "openwisp_monitoring.check.tasks.auto_create_ping",
            ],
            [
                "openwisp_notifications.tasks.update_superuser_notification_settings",
                "openwisp_notifications.tasks.create_superuser_notification_settings",
                "openwisp_notifications.tasks.superuser_demoted_notification_setting",
            ],
        ]

        def _test_celery_task_registered(container_name):
            container_id = self.docker_compose_get_container_id(container_name)
            celery_container = self.docker_client.containers.get(container_id)
            max_retries = self.config['services_max_retries']
            delay_retries = self.config['services_delay_retries']
            last_result = None
            output = ''
            for attempt in range(max_retries):
                last_result = celery_container.exec_run(
                    'celery -A openwisp inspect registered'
                )
                output = last_result.output.decode('utf-8')
                if last_result.exit_code != 0:
                    if attempt != max_retries - 1:
                        time.sleep(delay_retries)
                        continue
                    self.assertEqual(last_result.exit_code, 0, output)
                missing_tasks = [
                    expected_output
                    for expected_output in expected_output_list
                    if expected_output not in output
                ]
                missing_groups = [
                    expected_group
                    for expected_group in expected_any_output_groups
                    if not any(
                        expected_output in output for expected_output in expected_group
                    )
                ]
                if not missing_tasks and not missing_groups:
                    return
                if attempt != max_retries - 1:
                    time.sleep(delay_retries)
                    continue
                if missing_tasks:
                    self.fail(
                        'Not all celery / celery-beat tasks are registered.\n'
                        'Expected celery tasks not found:\n' + '\n'.join(missing_tasks)
                    )
                self.fail(
                    'Not all celery / celery-beat tasks are registered.\n'
                    'Expected at least one celery task variant not found:\n'
                    + '\n'.join('\n'.join(group) for group in missing_groups)
                )

        with self.subTest('Test celery container'):
            _test_celery_task_registered('celery')

        with self.subTest('Test celery_monitoring container'):
            _test_celery_task_registered('celery_monitoring')

    def test_radius_user_registration(self):
        """Ensure users can register using the RADIUS API."""
        username = f"signupuser{int(time.time())}"
        email = f'{username}@signup.com'
        url = f'{self.config["api_url"]}/api/v1/radius/organization/default/account/'
        response = requests.post(
            url,
            json={
                'username': username,
                'email': email,
                'password1': 'rLx6OH%[',
                'password2': 'rLx6OH%[',
            },
            verify=False,
        )
        self.assertEqual(response.status_code, 201)
        # Delete the created user
        self.login()
        self.get_resource(username, '/admin/openwisp_users/user/', 'field-username')
        self.objects_to_delete.append(self.base_driver.current_url)

    def test_freeradius(self):
        """Ensure freeradius service is working correctly."""
        token_page = (
            f"{self.config['api_url']}/api/v1/radius/"
            "organization/default/account/token/"
        )
        request_body = "username=admin&password=admin".encode('utf-8')
        request_info = request.Request(token_page, data=request_body)
        try:
            response = request.urlopen(request_info, context=self.ctx)
        except (urlerror.HTTPError, OSError, ConnectionResetError):
            self.fail(f"Couldn't get radius-token, check {self.config['api_url']}")
        self.assertIn('"is_active":true', response.read().decode())

        container_id = self.docker_compose_get_container_id('freeradius')
        freeradius_container = self.docker_client.containers.get(container_id)
        freeradius_container.exec_run('apk add freeradius freeradius-radclient')
        result = freeradius_container.exec_run(
            'radtest admin admin localhost 0 testing123'
        )
        self.assertEqual(result.exit_code, 0)
        self.assertIn('Received Access-Accept', result.output.decode('utf-8'))

        remove_tainted_container = [
            'docker compose rm -sf freeradius',
            'docker compose up -d freeradius',
        ]
        for command in remove_tainted_container:
            subprocess.Popen(
                command.split(),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=self.root_location,
            ).communicate()

    def test_containers_down(self):
        """Ensure freeradius service is working correctly."""
        cmd = subprocess.Popen(
            ['docker', 'compose', 'ps'],
            universal_newlines=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=self.root_location,
        )
        output, error = map(str, cmd.communicate())
        if 'Exit' in output:
            self.fail(
                f'One of the containers are down!\nOutput:\n{output}\nError:\n{error}'
            )


if __name__ == '__main__':
    unittest.main(verbosity=2)
